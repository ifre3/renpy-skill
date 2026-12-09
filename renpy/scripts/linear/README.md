# linear/ — 剧情线性模式

> **要点已内联到 [../README.md](../README.md)「linear/ — 剧情线性模式」一节**，本文件只留子命令速查。

给 Ren'Py 游戏增加 / 修改**线性模式**（按顺序自动串剧情，跳过沙盒地图导航）。

| 命令 | 适用游戏 | 作用 |
|---|---|---|
| `analyze <游戏目录>` | 任意 | 检测线性机制（自带入口优先）、**导航层调度器**、链式路由文件，统计场景候选 |
| `lint <游戏目录> [--chain F] [--table] [--txt PATH] [--json]` | 已有补丁（链式 / 表驱动） | 链式：幽灵 flag / 编号错位 / 日期算术 / 重复块 / 钩子覆盖；表驱动：表项存在性 / 完成 flag 真实性 / 出口覆盖 / 编号回退 / 表外漏排 / **场景内分支漏登记**（落穿进来、或 `call screen` 弹出的屏里 `Jump()` 的目标没写进 `LM_NOREDIRECT`，内容会被静默跳过）；`--txt` 另导出人读的事件排列清单 |
| `add <游戏目录>` | 纯沙盒（无调度器、无既有链） | 生成 `game/zzz_linear_mode.rpy` 补丁 |
| `modify <游戏目录>` | 自带事件表 | 校验完整性、导出 CSV、`--append-new` 追加遗漏 |
| `lm_verify.py <游戏目录> [--patch FILE]` | 表式补丁（`zzz_linear_mode.rpy`） | 四项结构审计：A 表完整性 / B 顺序 hazard（提示，非失败）/ C 外部依赖（硬伤）/ D FF 守卫语义；退出码 0 = A/C/D 通过，1 = 有问题。独立脚本不入门面，直接 `python linear/lm_verify.py` 运行 |
| `lm_jump_scan.py <游戏目录> [--patch FILE] [--fan-in N] [--json]` | 表式补丁 | 扫**场景体内的 `jump`**：目标是表内场景、跳过集、纯导航（无台词）或高入度调度中心以外的，都判定为「这条分支会被回调当成场景结束而整段跳过」。补 `lint` 第 8 项够不到的菜单选项 `jump` 与普通 `jump`。退出码 0 = 无可疑，1 = 有可疑/动态出口 |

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
```

**事件排列清单（`--txt PATH`）**：只对表驱动补丁有效（链式补丁没有固定顺序表，会打一行 WARN 后跳过）。相对路径按**项目根**解析——清单是交付给人看的，放游戏根；写进 `game/` 会被 lint 扫、被 distribute 打包，非 ASCII 名还会报 note。清单四段：结论 / 逐条排列（序号、label、来源行、门控、场景首句、`if day ==` 与回跳提示）/ 门控补偿表 / 静态体检明细。生成靠解析、不靠手抄，所以改表后能直接 diff。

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

**自带入口优先**：`analyze` 一旦报「检测到已内置线性机制」，结论固定为「用游戏内
Linear 入口」，链/表只作附带信息；原链有缺陷用 `lint` 定位后在原文件最小修复。
链文件按「单 label 内 ≥5 块且占全文 ≥60%」识别，散块（如 `IrisEvents` 2/4）不再误报。
2026-12 教训：把自带 `linearstuff.rpy` 改名 `.bak`、换队列表补丁属于乱改，恢复成本
远高于一行编号修复。已知边界与手动干预方式见 [../README.md](../README.md)。
