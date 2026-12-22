# sandbox_linear_design — 沙盒与线性模式：架构范式与社区验证经验

> 场景：正在写 / 改一个带自由探索（沙盒）或主线自动推进（线性）的 Ren'Py 游戏。
> 本文件回答「沙盒怎么组织事件、线性怎么串剧情、两者怎么共存」。
> 社区经验台账（来源/渠道/更新机制）见 [community_playbook.md](community_playbook.md)。

> **场景 → 章节反查**（只读你现在那一步，别通读）：

| 你要做什么 | 读哪一节 |
|---|---|
| 先判该不该动（游戏是不是自带线性） | 零、铁律 |
| 沙盒/线性是什么关系、社区共识 | 一 |
| 沙盒游戏的事件怎么组织 | 二 |
| 完整线性模式模板 | 三 |
| 保留选项、只跳过沙盒重复刷 | 三·五 半自动线性 |
| 给第三方沙盒游戏加线性（默认路线） | 三·六 导航层接管 |
| 事件表驱动落地 / 场景内分支入口 | 三·七、三·七·一 |
| 玩家构建 vs 调试构建 / 解谜、QTE 场景 | 三·七·二、三·七·三 |
| 实跑对照 / trace | 三·八 |
| 有事件排列 txt 之后怎么定稿 | 七（7.1–7.5） |
| 社区踩过的坑 | 八 线性化社区预警 |
| 事件追踪器 / 提示系统 | 五 |
| 不知道先做什么 | 六 给 AI 的落地顺序 |

## 零、铁律：游戏自带线性模式时，不许「另写一份」

判据（任一命中即视为自带）：`gamemode*` 变量的 `default`/赋值、`label linear*:`、
`jump linear*`（含 `jump lineareventlist`）、`get_event_list` 事件表、开局或设置里的
模式菜单。`linear analyze` 会把这些列在「检测到已内置线性机制」下。

命中后的正确做法：

- 直接用游戏内入口，**不叠加补丁**（`linear add` 会拒绝，不要加 `--force` 绕过）；
- **不把原链改名停用**（`linearstuff.rpy` → `.bak`）再写一份替身顶上；
- 原链有问题先 `python linear_mode.py lint <游戏>` 定位，再在**原文件里最小修复**
  （改一个 flag 名、补一个出口跳转），改完 lint 复跑。

反面案例（2026-12，FriendshipClub 0.18）：原链 `linearstuff.rpy` 由 `gamemod2`
入口 + 170 处 `jump lineareventlist` 钩子驱动，被改名 `.bak`、换成
`zzz_linear_mode.rpy` 队列表补丁。恢复成本：复原 `.rpy` + 移走补丁 + 重编译；
真正该做的只是一行修复——链里 `mainevent66flag` 应为 `mainevent67flag`（编号错位，
`me66` 这段剧情不存在，flag 永远不置位 → 回到链路会重播 me67）。

## 一、两种模式的社区共识

社区（Lost in You 作者 atrX 原话 + F95/Discord 玩家反馈，2026-10 核实）对双模式设计
已有一致看法：

- **Linear 模式**：按顺序自动播放全部主线事件；砍掉「用于在沙盒里刷属性/解锁」的
  可重复场景。是多数玩家的首选（作者在 Discord 的反馈：线性更受欢迎）。
- **Sandbox 模式**：地图自由探索，事件由 时间 × 地点 × 条件 触发；保留可重复场景、
  奖励场景（如 Lost in You 房间里的 wordle 谜题只在 sandbox 解锁）。
- **双模式共存是成熟做法**：开局菜单二选一 + 设置菜单随时切换（Lost in You）；
  Dissonance 0.14 则直接默认线性、注释掉了进沙盒的入口（内容未做完时的做法）。
- 设计分工一句话：**linear 保证故事不 miss，sandbox 保证自由与奖励**。切换时应保留
  两边的完成 flag 互认，避免「切回 sandbox 后事件状态对不上」。

## 二、沙盒范式（AfterDark 0.26 脚本核实）

沙盒游戏的通用分层（多个发行版实测同一模式）：

```
时间状态机 → 地图层 screen → 地点层 screen → 调度 label → 事件 label
```

1. **时间状态机**：`day`（0=周日…6=周六）× 时段（morning/noon/evening/night 拆文件）+
   累计天数 `totaldays`；推进函数 `pass_time() / next_day()`。时段不只看一个变量时，
   以实际拆分的 screen 文件为准（AfterDark 的 `max_time=2` 与四段屏幕并存）。
2. **地图层**：每个时段一个 `*_screen`，地点用按钮对象注册，例如
   `class_click(name, image, action=Jump("mapweekdaynoon_park"), pos)`；
   未解锁地点直接提示 "unavailable right now" 并返回（**解锁靠故事 flag，不做就永远锁**）。
3. **地点层**：地点屏幕里角色同样注册成可点击按钮，`action=Jump("library1_yuki")`。
4. **调度 label**：角色入口 label 内是纯 `if/elif` 条件链，例如 `yukilibraryevents`：
   ```renpy
   label yukilibraryevents:
       if storydream1 == 1 and storydream2 == 0:   jump library_yuki      # 主线前置
       elif yukilibraryintro == 0:                  jump yuki_library_intro
       elif Yuki.affection >= 10 and yuki5event == 1 and yuki10event == 0:
           jump yuki_10_event                       # 好感 + 事件链
       else:                                        jump library_yuki
   ```
5. **事件层**：纯剧情 label，播完设完成 flag（`yuki5event = True` 等）。

**关键规律**：事件的「可玩性」= 时间 × 地点 × flag × 好感 全满足。调度 label 的
if/elif 链就是**事件依赖图的现成实现**——做事件追踪器/线性化排序都从这里读，不要
自己另造一份条件表。

## 三、线性模式实现模板（Dissonance 0.14 linear.rpy 源码核实）

**适用范围先划清**：这套 call 链模板是**作者自己**在主源码里维护时用的
（Dissonance 就是作者本人写、自己改剧情顺手改链）。给**第三方游戏**打线性补丁时
不要照抄——见「三·六 导航层接管范式」，那里才是默认路线。

给沙盒游戏加线性模式的最小完整骨架（作者自用，社区多个游戏同款）：

```renpy
# 1) 全局模式开关 + 开局/设置菜单（Lost in You 支持设置内随时切换）
default gamemode = "sandbox"
# 开局菜单里 "Linear" → $ gamemode = "linear" → jump start2 … → jump linear

# 2) 线性主入口：清返回栈，按章节完成 flag 依次 call
label linear:
    $ renpy.set_return_stack([])        # 防止事件 return 回错地方
    if pro_complete == False:  call linear_pro
    if ch1_complete == False:  call linear_ch1
    ...
    jump linear_end

# 3) 章节链：按事件完成 flag 顺序 call，手动设星期 + 时间跳跃文字
label linear_pro:
    if day_one == False:
        call day_one
        call day_one2
        "{i}A week passes...{/i}"
    if day_16 == False:
        $ week = 1
        call day_16
        "{i}Days pass...{/i}"
    ...
    return

# 4) 结束菜单
label linear_end:
    "You've reached the end of current content!"
    jump linear_menu
```

要点：
- **事件完成必须设 flag**，重进 linear 自动跳过已完成的（flag 名 == 事件 label 名的
  规律见下节，可自动化）。
- 时间由链手动推进（`$ week = N` / 赋值 `day/time`），玩家不再有「时间流逝」按钮。
  **这是本模板最大的成本**：每个节点都要手写日期，节点一多就会算术漂移（周六 +1
  写成周二这种）。所以作者自用可以用，第三方大规模排线不要用。
- 好感/欲望型事件在无日常时不会自然达标，需要**补偿**：开局调满全角色，或链内补丁
  （Dissonance 实测写法：`if yoshie_lust >= 1: $ yoshiegrind = True`）。
- 补丁式落地：独立 `zzz_linear_mode.rpy`、不改原脚本、删除即还原（renpy-skill 已有
  `linear add` 工具自动生成，见 scripts/README「linear/ — 剧情线性模式」一节）。

## 三·五、半自动线性范式（选项保留、沙盒跳过）——2026-10-31 用户决策沉淀

AfterDark 0.26 线性模式改造（renpy-skill `linear add` 生成补丁）确立的第三条路线，
与 LostInYou 全自动（忽略事件要求）和 Dissonance call 链不同，社区同样有玩家偏好：

**设计原则一句话：选项与分支保留，沙盒机制跳过。**
- **保留**：剧情内的 `menu` 选择、分支路线、QTE 判定——玩家自己选，线性模式不剥夺选择权
- **跳过**：日常/地图/时间推进等沙盒机制（导航标签：class_scene、weekday_*、map*、睡眠过渡等）

**实现形态**（label callback 拦截，见 `linear add` 生成器）：
- 剧情标签（LM_STORY）播完 → 游戏跳向导航标签 → 回调拦截 → 自动跳到下一个剧情标签
- `menu` 语句在剧情标签**内部**，callback 不会干预（label 已进入表内）→ 菜单自然停住等玩家，
  选完继续自动播放——这是"选项保留"的实现基础，**不要用 mode_callbacks 自动选菜单破坏它**
- 表外标签分类是质量关键：剧情性标签（actualintro/story1congun 这类）必须纳入白名单，
  否则会被误当导航跳过导致断片；导航标签不能入表（否则自动播放会卡住不跳）

**状态补偿**：沙盒机制跳过 → `totaldays`/好感度冻结 → 门控事件前自动补齐（LM_GATES 表）。

**好感类事件的取舍（2026-12 经验，省表项的第一刀）**：线性模式不保留"攒好感"的过程，
只保留它解锁的结果。

- **不排**：纯攒数值的小事件（+1/+2 好感、闲聊、送礼、随机搭话）。线性下它们不产生任何
  门控价值，排进去只拖长流程、多几十个表项和一堆 flag——这些 flag 还会成为新的漂移源。
- **必须排**：好感**门控**事件本身（要求 `affection >= N` 才解锁的剧情）。它是剧情的门，
  不是过程。
- **照常排**：顺带给好感的剧情事件。给数值是副作用，剧情才是本体。
- **实现最短路径**：门控前用 `LM_GATES` 把数值一次性补到阈值（"补数值"替代"攒数值"）。
  补三五行，比排几十个事件省事，也不动存档结构；玩家在沙盒模式里攒过的进度不受影响
  （线性补丁只读原 flag，不写镜像 flag）。

判断口径：这个事件**离开它是为了达标，还是为了看它**？达标 → 丢掉补数值；看它 → 保留。
**进度标记**：可选 `lm_done` 集合记录已播场景，目录标灰，重进线性可续播（对标 Dissonance
完成 flag 的 `if day_one == False` 模式）。

**工具护栏（2026-11 起，2026-12 加固）**：`linear add` 生成前会检测游戏自带线性机制
（`game_mode`/`gamemode`/`gamemodelinear` 变量、`label linear*:`（含
`lineareventlist`）、`jump linear*`（含 170 处 `jump lineareventlist` 钩子）、
`get_event_list` 事件表、模式切换按钮），命中即拒绝生成并列出证据，需 `--force`
才越过——且提示里明确禁止「改名停用原链后另写一份」。**但"检出模式变量"不等于
"官方入口可用"**：AI 或前人手写的后置链也会写 `gamemodelinear = True`，从而骗过
这条护栏。所以现在 `linear analyze` 会额外做三件事：

1. 检测**导航层调度器**（`daypassage`/`weekdaylunch`/`go*` 里的 `if -> jump` 链），
   命中就提示「接管导航层、复用作者 if 链」，而不是手抄；
2. 检测**链式路由文件**：单 label 内密集排布 ≥5 块且占全文 ≥60% 才算链
   （旧阈值 ≥2 会把事件脚本里的散块、`IrisEvents.rpy` 2/4 这类误报成补丁）；
3. **自带机制优先**：检出内置入口时，结论固定为「用自带入口、不要叠加/停用」，
   链与表只作附带信息——旧版先判链，一条误报就能把结论顶成「重建」，这是
   2026-12 那次乱改的直接诱因。

`linear lint <游戏>` 是这件事的检查器：幽灵门控 flag（判定但从未置 True）、
flag↔label 编号错位、`totaldays` 增量与星期贴图不一致、重复块、目标标签不存在/
6 跳内不置位、入口无返回钩子、链外剧情未被覆盖。**动链前后都跑一遍**（自带链也是）。

**与另两条路线的对比**：

| 路线 | 代表 | 选项/分支 | 沙盒机制 | 状态处理 |
|------|------|-----------|----------|----------|
| 全自动 | LostInYou | 事件内部分支保留，但调度忽略全部要求 | 跳过 | 固定星期（官方承认日期难维护） |
| call 链（作者自用） | Dissonance | 线性链里手动 call 场景，选项跟随场景 | 跳过 | 每场景显式 `$ week = N` + 过渡文字 |
| **导航层接管（第三方默认）** | **§三·六 / AfterDark 补丁** | **剧情内 menu 保留，玩家自选** | **接管 day*/weekday* 导航标签** | **复用作者调度器 + 单一 `lin_advance` 日期函数** |
| **表驱动 + 播完记账（§三·七）** | FriendshipClub 0.18 改造版 `zzz_linear_mode.rpy`——**仅当游戏没有自带入口时**；已有入口就用原链（§零） | 场景内选项跟随 | 回调只拦「事件结束标签」，不拦 `day*`/`go*` | 单一 `lin_advance`；按表项记账，不维护镜像 flag |
| 后置手写链（反面样本） | FriendshipClub 0.18 `linearstuff.rpy`（AI 生成，非作者；但它是该版本实际生效的线性入口 → 只能最小修复，不许改名停用后替换，见 §零） | 场景内选项跟随 | 另造 152 块 `if flag == False` 链 | 151 个镜像 flag + 每块手写星期贴图 → 编号错位/日期漂移/幽灵 flag |

**适用判断**：游戏剧情内选项影响分支/好感时用半自动（保留可玩性）；剧情纯粹线性只想
"看故事"时用全自动；作者自己维护用 call 链。第三方 mod 场景只能选半自动/全自动（不改原脚本）。

**读这张表的三个结论**：
- 有原生调度器（`daypassage` 一类）的游戏，第三方改线性一律走「导航层接管」；
  手抄全量 call 链不是"另一种风格"，是**高缺陷率路线**（FriendshipClub 实测）。
- 表里出现「152 块手动链 + 151 个镜像 flag」这种规模，本身就是设计警告：镜像越多，
  同步点越多。
- 看到某个"官方线性模式"却带 `linearstuff.rpy` 这种独立文件，先怀疑它是外挂补丁
  而非作者原生，用 `linear lint` 验证。**但怀疑≠可以替换**：只要这个入口是当前版本
  实际在用的（玩家按 Linear 就走它），就在原文件里修，别改名停用再写一份（§零）。

## 三·六、导航层接管范式（第三方改线性的默认路线）

**问题**：游戏本身已有调度器（`daypassage` 按 `day` 分发到 `goweds/gothur/…`，
`weekdaylunch` 里 `totaldays >= N and flag -> jump meXX` 的 if 链），再写一条平行链
就有两个真相源：事件顺序、日期、门控各写一遍，必然漂移成「链说周二、调度器说周六」
「me19 判 mainevent17flag」这类错。FriendshipClub 0.18 的 152 块链就是这样坏掉的，
而它作者那套调度器本身是好的。

**做法**：不碰事件脚本，只在导航层换掉循环。

```renpy
# zzz_linear_mode.rpy —— 单文件补丁，删除即还原
init python:
    LIN_NAV = {"daypassage", "daystart", "dayending", "weekdaylunch", "weekendmorn",
               "weekendeve", "goweds", "gothur", "gofri", "gosat", "gosun"}
    config.label_overrides.update({n: "lin_step" for n in LIN_NAV})

    def lin_advance(n=1):
        store.totaldays += n
        store.day = (store.day - 1 + n) % 7 + 1     # 与游戏的 1=Mon…7=Sun 对齐
        store.weekdayname = ...
```

```renpy
label lin_step:
    $ lin_advance(1)
    jump daypassage          # 复用作者分发与事件 if 链
```

要点：
1. **顺序来自作者调度器**，不另写；要调节奏就改 `lin_advance` 的步长/门控补偿，
   而不是复制 150 个 `if`。
2. **日期只有一个写入口**（`lin_advance`）；星期贴图交给作者 `go*` 标签，
   补丁里不再 `show monday`，就不会出现「周六 +1 显示周二」。
3. **flag 由事件自己置位**（作者原本就设）；不维护镜像 flag，也就没有幽灵 flag
   和编号错位的机会。
4. 门控要好感/数值达标时，用一张小补偿表在 `lin_advance` 里调，不挪事件体。
5. 旧链文件若已存在（如 `linearstuff.rpy`），不设它的开关变量
   （`gamemodelinear` 保持 False），其 155 个 `if gamemodelinear == True` 钩子全部休眠，
   无需改 32 个事件脚本。
6. `config.label_overrides` 在 Ren'Py 8.x 可用（`renpy/config.py`）；要拦截"任意跳向
   导航标签"而不仅是列表内名字时，再用 `config.label_callbacks` 兜底。

## 三·七、表驱动落地（FriendshipClub 0.18 改造版，2026-11 实测）

> ⚠️ 本节是给**没有自带线性入口**的游戏准备的。FriendshipClub 0.18 本身有
> `gamemod2` + `lineareventlist` 入口，2026-11-28 按本节替换掉原链属于**乱改**，
> 2026-12-03 已恢复原链并在原文件里修编号（§零）。要复刻本节形态，先确认
> `linear analyze` 没有打出「检测到已内置线性机制」。

**什么时候轮到它**：游戏有导航层调度器，但调度器**只覆盖主线**——FriendshipClub 的
`weekdaylunch` 只有 30 条事件分支，而全游戏事件型 label 有 343 个，角色事件散在
`healthoffice`/`claraoffice` 这类地点标签里。这时「接管导航层即得全序」不成立，
`analyze` 会打出：`调度器只覆盖 43 / 345 个事件 → 顺序表 + 调度器兜底`。

**形态**（单文件、删掉即还原、事件脚本一个字不改）：

```renpy
default lin_done = []      # 已播完的表项
default lin_cur = ""       # 正在播的表项
default lin_pending = ""   # 待生效的切换请求

init -2 python:
    LIN_ORDER = ["me1", "saeevent1", ...]        # 顺序表（唯一手写项）
    LIN_END = {"lineareventlist", "lineareventlistchp2",
               "dayending", "daypassage", "weekendpassage", "weekendeve", "phoneending"}

    def lin_flag(name):                          # label -> 它自己的完成 flag
        if name.startswith("me"):
            return "mainevent%sflag" % name[2:]   # me8 -> mainevent8flag
        return name.replace("event", "eventcheck", 1)   # saeevent1 -> saeeventcheck1

    def lin_step(advance=True):                  # 播完才记账 → 推一天 → 取下一个
        ...
    def lin_cb(label, abnormal):                 # 进表项只记 cur，进 LIN_END 才 step
        ...
```

**五条硬经验**（每条都是实际踩出来的）：

1. **`LIN_END` 要按实测统计，不能凭直觉列**。把表里每个事件的 `jump` 目标数一遍，
   真正出现过的只有 7 个（`lineareventlist(chp2)`、`dayending`、`daypassage`、
   `weekendpassage`、`weekendeve`、`phoneending`）。把 `daystart`/`weekdaylunch`/`go*`
   也塞进拦截名单是多余且危险的——万一某事件中途跳过去，会被当场切走。
2. **完成标记打在出口，不打在入口**。入口记账 = 玩家中途存档退出后该事件永久跳过。
   入口只记 `lin_cur`，出口再 `append` 到 `lin_done`。
3. **切换只在安全点生效**。按钮只写 `lin_pending`，在事件结束/换日标签才落入
   `gamemodelinear = True/False`；点击瞬间跳走会劈断正在播的事件。
4. **沙盒→线性要预填，且必须容忍幽灵 flag**。用第 2 条那个命名规律从事件自身 flag
   反推已完成项（省掉上百行映射表），全项目从未置 True 的 flag 永远预填不上，事件
   会重播一次——可接受退化，但要知道它存在。
5. **`config.label_callbacks` 会在 `default` 变量生效前触发**（`splashscreen`、
   `_errorhandling` 阶段）。回调第一行必须 `if getattr(store, "lin_done", None) is None: return`，
   否则直接 `AttributeError: 'StoreModule' object has no attribute 'lin_done'`。

**验收**：`linear lint <游戏> --table`（表项存在性 / 重复 / 完成 flag 是否真被置位 /
出口覆盖 / 编号回退 / 表外带钩子的 label 漏排）。lint 会自动识别表驱动写法，
不需要手工指定 `LIN_ORDER` 在哪。

**必交一份事件排列清单**（`<游戏根>/线性模式事件排列.txt`，交付物、不进 `.cache/`）：
序号 / label / 文件:行 / 门控（totaldays、好感）/ 场景首句 / 备注，末尾附门控表与
"读在前写在后"的 flag 清单。它承担 lint 覆盖不到的三件事——① 人眼过一遍顺序像不像
剧情走法；② 门控抬升后 `day` 落在星期几（抬升是单调的，抬到 30 之后 `day` 会长期停在
同一个值，凡场景内有 `if day ==` 分支的地方都要点出来）；③ 改表前后做 diff，比读 150
行 LM_STORY 快。生成要求：脚本从补丁解析出表，别手抄编号；表一变就重生成。

**已知边界**：表止于最后一个手写项；之后的章节若靠事件内部 `jump` 续接，能播但不进
`lin_done`，续播定位会停在表尾。要让新章节也精确续播，就得把那段补进表——这是
表驱动方案的固有维护成本，跟 LostInYou 的「表里没有的事件永远不播」是同一枚硬币。

### 三·七·一、场景内分支的三条入口，漏一条就丢一段（2026-12 AfterDark 实测）

回调的判定是「进了不在表里、又不在跳过名单的 label → 跳到下一场」。所以凡是能从
**场景内部**进的标签，都必须登记进 `LM_NOREDIRECT`，而入口有三条，只查第一条会漏：

| 入口 | 长相 | 漏登记的后果 |
|---|---|---|
| 脚本跳转 | `jump sub_branch` | 直接从分支入口被拉走 |
| **落穿** | 上一个 label 没有 `jump`/`return`，直接 `label sub_branch:` | 演到一半被拉走；`first_fight` → `retry` 就是这样，整段巷战 QTE 静默消失 |
| **screen 里的动作** | `screen retry: imagebutton action Jump("retry")` | 玩家点了才触发，平时看不出来（`retry`/`qte1` 漏登记时，失败重试等于跳过整场） |

`linear lint <游戏> --table` 现在会同时扫这三种：只把「落穿」和「剧情场景里 `call
screen`/`show screen` 真会弹出的屏」算进来（沙盒地图、教室、画廊那几百个 `Jump`
属于线性模式根本不会显示的面板，报了只会淹掉真问题），落穿目标若没有台词（`day_cycle`
这类纯导航）也不报。

**登记前先问自己**：这个标签是「场景内部继续演」，还是「这个场景结束了」？前者登记，
后者让它被接管。拿不准时看它有没有台词和 `jump` 出口——有台词、演完才跳导航的，基本
都是内部分支。

### 三·七·二、玩家构建与调试构建要分开（2026-12 用户决策）

纯观看场景不需要目录、变量助手、FF 这些调试面板，它们各自带一类风险：目录的
`Jump` 绕过 `lm_done` 与门控补偿；变量助手是 `exec` 直接改 store（误输入静默改坏
日期/好感）；FF 是全补丁副作用最重的一段（`eval` 路由条件 + 循环改 `totaldays` 再回滚）。
用一个常量把入口全关，比删代码更好维护：

```renpy
define LM_DEV_UI = False        # 玩家构建：无悬浮按钮、无快捷键、无 FF
default lm_auto = True          # 纯观看默认就开线性（没有按钮可点，必须默认开）

screen lm_overlay():
    if LM_DEV_UI and not main_menu and lm_overlay:   # 关掉时屏幕上什么都不挂
        ...
        key "shift_K_l" action Show("lm_directory")

screen lm_directory():
    if LM_DEV_UI:               # 关掉时即使被 Show 出来也是空白，点不到跳转
        ...
```

要点：① 关掉 UI 就必须 `lm_auto` 默认 True，否则玩家没有开关，线性模式永远不启动；
② 兜底逃生口只能做在**玩家本来就在用的界面**上 —— 在 `screens.rpy` 的 preferences 屏
里加一组与已有选项同构的单选，直接 `SetVariable("lm_auto", True/False)`（照抄本作
"Quick Menu" 那组的写法最稳）；`selected lm_auto` / `selected (not lm_auto)` 要写上，
否则两个按钮长得一样、玩家看不出当前状态。**不要**指望控制台 `Shift+O`：发行版常带
`define config.developer = False`，玩家构建根本没有控制台（AfterDark 就是这种情况，
且 `script.rpy` 与 `quest.rpy` 对 `config.developer` 的定义还互相冲突）；③ 悬浮按钮钉在
右上角会和游戏的日期图标抢位，关掉顺带解决这个观感问题；④ 调试时把 `LM_DEV_UI`
改 True 就全回来，不用恢复备份。

## 三·七·三、解谜 / QTE 场景：循环不是死锁，但要看三处登记（2026-12-09 新增）

线性模式保留菜单，所以遇到「必须动手」的场景时观众会突然从「看」变成「玩」。这类
场景容易让人误以为补丁卡死，实际要分开判断：

| 观感 | 真实原因 | 怎么确认 |
|------|----------|----------|
| 反复回到同一个菜单，像卡住 | 失败分支重置状态后 `jump <loop>` 回起点 | 看失败标签在不在跳过集；循环标签在不在顺序表 |
| 这段剧情没了，直接进下一场 | 场景内 `jump` 的目标没登记，回调当成「上一场演完」 | 跑 `lm_jump_scan.py` |
| 一按 ESC / 右键就跳场 | 一般不是键位问题：`_` 开头标签被放行、`main_menu`/`after_load` 在保护集 | 查 `config.keymap` 有无覆盖、菜单里是否 `suppress_overlay` |

要点：

1. **循环标签进顺序表，失败标签进跳过集**。循环标签（`xxx_puzzle_loop`）是场景锚点，
   放表里；失败分支（`xxx_puzzle_fail`）只负责重置后 `jump` 回循环，属场景内分支，必须
   写进 `LM_NOREDIRECT`，否则失败一次就被甩到下一场，玩家再也回不到谜题。
2. **循环 ≠ 死锁**，只要循环体的菜单里始终存在一个能推进的选项，玩家最坏是原地打转，
   不会卡死；把这点跟用户讲清楚，比改算法有用。分支顺序错一步就重置、重置只改状态不
   扣东西，是正常设计。
3. **玩家构建里没有「跳过解谜」按钮**（`LM_DEV_UI=False` 只留设置页开关），所以这类
   场景必须原样可玩：不要为了「全自动观看」把菜单自动选掉，那会直接把谜题变成随机通过。
4. 顺序表的顺序**不需要**为解谜场景特殊照顾，它们本来就在原地播；要动的是登记集。

自查命令（表式补丁，两件一起跑）：

```bash
python linear/lm_verify.py    MyGame-1.0-pc    # 结构四项: 表完整性/顺序/外部依赖/FF 守卫
python linear/lm_jump_scan.py MyGame-1.0-pc    # 场景体内 jump 会不会被劫持
```

`lm_jump_scan.py` 的判定口径（避免噪声）：目标是表内场景、在
`LM_NOREDIRECT|LIN_NOREDIRECT|LM_SKIP`、无台词（纯导航）、或入度 ≥ `--fan-in`（默认 4，
时间/日程调度中心）→ 都不报；四条都不满足才报。AfterDark 0.26 实测：144 条顺序表，
命中 0 可疑、44 处调度中心（`weekday_evening` 入度 99、`class_scene` 入度 4），
即「场景内分支被劫持」这一类已清零。

## 三·八、运行时真相：trace 实跑对照（2026-12 新增）

前面几节解决的是「补丁写得对不对」，这一节解决「补丁跑出来对不对」。两者的证据强度不同：

| 问题 | 静态 lint 能答吗 | 谁能答 |
|------|------------------|--------|
| 表项标签在游戏里存在吗 | 能（查 label 定义） | lint |
| 完成 flag 会不会置位 | 能证伪（全项目没有置 True 赋值 → 幽灵） | lint |
| 每个表项有没有回链出口 | 能（钩子/跳转存在性） | lint |
| 玩家实际按什么顺序看到场景 | **不能**（任何静态分析都不行） | 实跑记录 |
| `totaldays` 一路是不是单调递增 | 不能（分散在几十处 `+=`，还有条件分支） | 实跑记录 |
| 门控事件是不是真的没重播 | 不能（重复块只是文本重复，不是运行时重复） | 实跑记录 |

所以「lint 全绿」只是必要条件。**别把它当交付证据**——这正是 LiL 那批 bug
（事件乱序、flag 漏设导致重播、日期计数没推进）在静态检查下全部隐身的原因。

实现：`linear trace` 装一个 20 行埋点补丁（`game/zzz_linear_trace.rpy`，删文件即还原），
走 `config.label_callbacks`（8.x；异常时回退 7.x 的单回调 `config.label_callback`，
若游戏已有单回调则串起来调用，不覆盖别人的）。每进一个 label 追加一行 JSON 到
`<游戏>/.cache/linear_trace.jsonl`：

```json
{"t": 1733126400.12, "label": "me12", "abnormal": false,
 "totaldays": 34, "day": 3, "lm_pos": 11, "in_call": false}
```

要点：

- **只追加文件，不改游戏状态**；`_in_replay` / `main_menu` 时跳过（回看和主菜单不算推进）。
- **读档会切段**：新开局与载入存档各写一条 `{"event":"start"|"load"}` 标记，`--report` 默认
  只算最后一个标记之后的那一段（`--all` 看全程）。不切段的话，「读档后没再播过的前半个流程」
  会被算成「表外/未播/顺序错」——这是最容易被读成 bug 的假警报。
- **`JumpException` 必须原样抛回**：label 回调里吞掉它会让 `renpy.jump` 静默失效
  （与 `lm_label_callback` 同一个坑）。其余异常一律自禁用。
- 写失败自动自禁用（`_LM_TRACE_DEAD`）——埋点绝不能把游戏拖慢或拖崩；
  `config.basedir` 不可写（打包/只读盘）时回退到 `config.savedir`。
- `_LM_TRACE_VARS` 是变量白名单，只记基础类型；想多记（好感、章节号）加名字即可，
  不存在记 `null`，不 eval、不反射。
- `--report` 六个判定：重复播放 / 顺序颠倒（相对顺序表，含逆序对计数）/
  表外剧情被播 / **`totaldays` 回退**（硬伤，必然重播日期门控事件）/ `day` 连续停滞 /
  未播覆盖（INFO，只说明这条线没走到）。退出码 0 无偏差 / 1 有偏差 / 2 没日志，`--json` 给 agent。
- **没有顺序表就不猜顺序**：只做重复与日期检查，并明说跳过了顺序判定。
  没有基准的顺序判断全是噪声。

读报告的方法：ERROR/WARN 里每条都带日志行号，回到源码定位；日志行号是「第几个 label
事件」，不是 `.rpy` 行号——所以报告里同时给出顺序表位次（`第 N 项`），两边一起看。

局限（必须知道，否则会把绿报告当全绿）：一次只覆盖走过的那条路线；日志是累积的，
换路线重跑前先备份或清掉（有分段标记，读档起步也能正确切段）；`call` 进来的子标签也会记
（`in_call` 可区分）；它证明「这一次跑对了」，不证明「所有分支都对」。

## 七、事件排列 txt 之后：顺序分析与线性化定稿步骤（2026-12-10 沉淀）

> 前置：补丁（`LM_STORY` 顺序表）和 `<游戏根>/线性模式事件排列.txt` 已生成。
> 本节回答「txt 出来之后还要做哪些分析，才能判断顺序自洽、把沙盒日程改线性」。
> 工作流顺序：**分析 → 排序定稿 → 补丁落地 → 静态校验 → 运行时对照**；不要在 txt 草稿上直接改补丁。

### 7.1 先跑工具把事实摊开（不凭直觉排线）

| 步骤 | 命令 / 动作 | 产出 |
|------|-------------|------|
| ① 机制体检 | `linear analyze <游戏>` | 判定自带线性机制 / 调度器 / 纯沙盒；列剧情候选与导航标签；路线建议 |
| ② 静态 lint | `linear lint <游戏> --table --txt 线性模式事件排列.txt` | 表项存在性、重复、幽灵 flag、出口覆盖、编号回退、表外钩子；同时重生成人读 txt |
| ③ 表式专项审计 | `lm_verify.py <游戏>`（结构四项：完整 / 顺序 hazard / 外部依赖 / FF 守卫） | flag 读写先后、缺保障来源、FF 过滤回归 |
| ④ jump 劫持扫描 | `lm_jump_scan.py <游戏>` | 场景体内 jump 会不会被回调甩到下一场（补 lint 覆盖不到的菜单 jump） |
| ⑤ 运行时对照 | `linear trace <游戏>` → 实跑一条主线 → `--report` | 重复播放 / 顺序颠倒 / 表外剧情 / `totaldays` 回退 / `day` 停滞（静态 lint 给不出） |

lint 只证伪，⑤ 才证明「这一次跑对了」；没走到的分支需另跑。

### 7.2 顺序分析要点（txt 逐条过，对照原生调度器）

1. **依赖图从调度 label 的 if/elif 链读**，不要另造条件表。每条事件满足「时间 × 地点 × flag × 好感」才解锁；链就是现成依赖图。
2. **累加型剧情 flag 不可预置**：被读场景（如 Grace 对质）依赖的前置场景（Izra climax）必须在表内先播并置位；只补数值（好感/天数），不补累加 flag。
3. **跨角色前置必须先排**：A 弧某场景要求 B 弧事件已发生（如 June 义工链要求 Lily 动物园 intro 已置位），把 B 的 intro 前移到 A 链之前。
4. **两段梦/章节交接之间要留缓冲**：原生隔了一整天日程循环；线性跳过日程后，交接处若直接相接会像刚醒又遇幻觉。补一条纯旁白过渡标签（不改 flag），插在相邻两场之间。
5. **主线不被支线打断**：仓库/战斗这类主线弧集中成段；支线角色弧按初见 → 好感门控 → 收尾分段排，不穿插在主线战斗中间。
6. **门控抬升后的星期固定**：`LM_GATES` 只升不降，抬到 30 之后 `day` 长期停在同一档；场景内凡有 `if day ==` 分支的地方都要点出来（txt 备注），确认固定走的那一支可接受。
7. **读在前 / 写在后**：审计标成「hazard」的条目逐条判定——是有意变体（quest 文案/出口分支）还是顺序错误；可接受的写进补丁 header，不可接受的调整顺序。

### 7.3 单人 / 后宫模式选项位（按游戏既有结构预留，不凭空造分支）

- **判定口径**：先看游戏原生是否已有单人线/后宫线 flag 或结局分流（`ending`/`route`/`harem` 类变量、结局菜单分支）。
  - **原生已有分流**：线性补丁按路线各排一份顺序表（或一张表带 `route` 标注），`LM_GATES`/`LM_ROUTER` 里按路线补门控；菜单选项照常保留给玩家选，补丁不自动替玩家定线。
  - **原生无分流**：线性化不新增恋爱线取舍；单人/后宫差异若存在，只体现在支线角色场景的收录与否上。需要时在补丁里预留一个模式开关变量（默认跟随原生），后续扩展路线表再接。
- **不要做的事**：不把后宫角色事件从单人线硬删成空壳；不在补丁里写「选谁」的强制跳转；不预置会改变原生结局的 flag。
- **落地形式**：模式开关与已有设置项同构（照抄本作「Quick Menu」那组单选写法），`selected` 双向标注；兜底逃生口只做在玩家本来就在用的界面上，不指望控制台。

### 7.4 沙盒推进改线性：节奏与日期适配

- **复用作者调度器**：有 `daypassage`/`weekdaylunch` 一类调度链时走「导航层接管」（三·六），不手抄上百块 call 链；顺序来自作者 if 链，补丁只接管日推进与兜底跳转。
- **日期只有一个写入口**：统一走一个 `lin_advance`（或补丁内等价的 `lm_day_for` 步长函数），不在多处赋值；星期贴图交给作者 `go*` 标签，补丁里不重复 `show monday`。
- **好感补偿替代攒数值**：日常导航跳过 → 好感冻结 → 门控事件前用补偿表一次性补到阈值；纯攒数值的小事件不进表（达标是目的，丢掉补数值），好感门控事件与顺带给好感的剧情照常排。
- **分步落地**：先跑最小链（主线 + 1~2 个角色完整链）实机抽测，再扩展；不要一次性全量排线。
- **交付清单**：补丁 .rpy + 事件排列 txt（序号 / label / 文件:行 / 门控 / 首句 / 备注 + 门控表 + 读在前写在后清单）；过程文件落 `.cache/<日期>_<任务>/`，不进 `game/`。

### 7.5 校验回归（补丁改动后必跑）

1. `lm_verify.py`：表完整性 / 顺序 hazard / 外部依赖 / FF 守卫——前提是「外部依赖」为 0。
2. `lm_jump_scan.py`：场景内分支不被劫持。
3. `linear lint --table --txt`：复核表结构并重生成 txt。
4. `linear trace --report`：实跑对照，重点看 `totaldays 回退` 与 `顺序颠倒`；表外剧情被播 = 表漏排。
5. 游戏自带 lint（`.rpy` 里 `jump` 目标不存在这类问题只有它查得到）。

## 八、线性化社区预警（Lessons in Love Linear Mode Mod 玩家实测）

F95zone 上 crustlord12 的 LiL 线性 mod（v0.3.1，2023-01）评论区是线性化的避坑实录。
以下 bug 全部是真实玩家报告，做线性化前先对照：

| 预警 | 后果 | 对策 |
|------|------|------|
| 事件乱序触发（"Reached Ayane's Prisoner before Backwards Spider Crawl"） | 剧情矛盾、支线永久缺失 | 排线前先梳理调度 label 的依赖链；主线依赖的支线前置必须先排 |
| 未维护 day/星期计数（"ERROR IN ADVANCING TO weekdays"） | 依赖星期的事件无限循环 → softlock | 链内每个节点明确赋值 day/week/time，事件播完递增 |
| 完成 flag 漏设 | 同一事件重复播放 | 每个被 call 的 label 播完必须设对应 flag |
| 完成标记打在事件**入口**（如回调里一进 label 就 `done.append`） | 玩家在事件中途存档退出 → 该事件被当成已完成，永久跳过 | 入口只记「当前在播」，出口（回链钩子/结束标签）才记账；两种出口都要覆盖 |
| 好感/欲望门控事件无补偿 | "拒绝 Ami 却仍播放 Wake Up Call" | 门控类型（二进制 flag vs 数值）分开处理，数值型统一补偿 |
| 切回 sandbox 状态对不上 | 存档进度错乱 | 双模式共享同一套完成 flag；切换入口记录当前进度 |

**命名规律（LiL mod 作者的发现）**：这个系列的游戏「99% 的情况下，场景 label 名与
标记它已播的变量名完全相同」——因此线性化与事件追踪可以按 `label 名 → 同名变量`
自动化枚举，不必手工维护映射表。

## 五、事件追踪器 / 提示系统（LiL 官方 + 汉化组 + Holiday Island）

「沙盒没提示 = 乱逛」是玩家公认痛点（Holiday Island 官方 FAQ 直接写「没有攻略」，
靠游戏内手机提示 + 玩家 mod 的 hint 解决；LiL 需要线性 mod 就是因为沙盒主线太难挖）。
三种已验证实现：

1. **官方 Event Tracker**（LiL 原版）：读原生 flag，只显示事件的 已解锁/已完成 状态，
   不给攻略文字。技术上就是「遍历事件表 + 按 flag 变色」。
2. **汉化组 Hint 面板**（Brainos 版 LiL）：自定义 screen + 手写事件条件表，逐条显示
   触发条件文字（"等待直到 Saturday 下午"），可按角色分类、条件满足变绿。纯加屏幕，
   不改事件逻辑、不碰存档，安全可逆。
3. **available missions 清单**（Lemma Soft 经典帖 t=46258）：维护一个可做事件列表，
   每完成一件往里加新条目——即追踪器的雏形；社区标准做法是 python 函数/类封装事件
   判定，避免散落 if/elif 难维护。

最小实现（与 LiL 提示面板同构）：

```renpy
init python:
    hint_events = [
        # (id, 角色, 标题, 条件表达式字符串, 提示文字)
        (37, "Maya", "爱猫溺亡金鱼缸挽歌",
         "day_of_week == 6 and time == 'afternoon'",
         "等待直到 Saturday(下午)."),
    ]
    def hint_ready(cond_str):
        return eval(cond_str)          # 条件表来自人工整理，eval 前自行校验白名单

screen hint_screen():
    tag menu
    use game_menu(_("提示"), scroll="viewport"):
        vbox:
            for ev in hint_events:
                text ("[ev[2]]" if hint_ready(ev[3]) else "{color=#888}[ev[2]]{/color}")
```

## 六、给 AI 的落地顺序

> 排序定稿后的分析/校验步骤见 [七](#七事件排列-txt-之后顺序分析与线性化定稿步骤2026-12-10-沉淀)；
> 本节是从判断路线到交付的全流程骨架。

0. **先判断路线，别先写代码**：`renpy-tools-cli.py linear analyze <游戏>`。
   输出里若有「导航层调度器」段落（`daypassage`/`weekdaylunch`/`go*` 带 if→jump 链），
   一律走「三·六 导航层接管」；没有调度器的纯沙盒才考虑 `linear add`。
   若 analyze 报「检测到后置链式线性补丁」，说明已有（可能是 AI 生成的）链，
   进入第 1 步。
1. **验收既有链**：`linear lint <游戏> [--chain game/xxx.rpy]`。
   - ERROR（幽灵 flag、目标标签不存在）→ 这条链不能沿用；
   - WARN（编号错位、日期算术、重复块）→ 逐条修；超过 10 条就直接重做，
     手抄链修不干净。
   退出码 1 表示查出问题（不是崩溃）。
2. 纯沙盒（无调度器、无既有链）→ `linear add <游戏>` 生成补丁（骨架自动做）；
   事件依赖梳理仍要读调度 label 的 if/elif 链排顺序。
3. **先跑最小链**（mainquest + 1~2 个角色完整链）实机抽测，再扩展；不要一次性
   全量排线（LiL mod 作者同样选择分步修 bug）。
4. 时间变量适配：AfterDark 用 `day/time/totaldays`，Dissonance 用 `day/week/seg`，
   接管方案里统一走一个 `lin_advance`，别在多处赋值。
5. 交付前跑一次游戏自带 lint（`.rpy` 里的 `jump` 目标不存在这类问题它才查得到），
   再跑 `linear lint` 复核链结构——记住它只证伪。
6. **实跑一次 `linear trace`**：装埋点 → 走一条主线到结局 → `--report`。
   重点看 `totaldays 回退` 与 `顺序颠倒`；表外剧情被播说明表漏排。
   报告绿了才算「这一次跑对了」，没走到的分支仍需另跑。

**反模式清单（每一条都在真实游戏里翻过车）**：

| 反模式 | 症状 | 正确做法 |
|--------|------|----------|
| 手抄 150+ 块 `if flag == False → jump` | 编号错位、幽灵 flag、重复块 | 接管导航层（三·六） |
| 每块自己 `show/hide <weekday> onlayer date` | `totaldays` 与贴图不一致，日期乱跳 | 交给作者 `go*`，或只留一个日期函数 |
| 给每个事件建镜像完成 flag | 事件置的 flag 与链判的 flag 不同步 → 重播 | 直接读作者原有 flag |
| 把外部链当"游戏原生线性入口" | analyze 说"直接用"，实则满是缺陷 | 先 `linear lint` |
| 靠 `jump` 硬接章节交接 | 第一章末尾绕开链直接进第二章 | 交接也走调度器/统一循环 |
| 把 `linear lint` 全绿当交付证据 | 乱序/重播/日期不动在静态下全隐身 | lint 只证伪；`linear trace --report` 实跑对照 |
| 跳过日程后两段梦/章节交接直接相接 | 刚醒又遇幻觉，节奏断裂 | 交接处补纯旁白过渡标签（不改 flag，登记跳过集），见 7.2-4 |
| 把后宫/单人取舍写进补丁强制跳转 | 替玩家定线、改动原生结局 | 先查原生分流 flag；无分流只预留模式开关，见 7.3 |
