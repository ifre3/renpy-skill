# linear/ — 剧情线性模式

> **要点已内联到 [../README.md](../README.md)「linear/ — 剧情线性模式」一节**，本文件只留子命令速查。

给 Ren'Py 游戏增加 / 修改**线性模式**（按顺序自动串剧情，跳过沙盒地图导航）。

| 命令 | 适用游戏 | 作用 |
|---|---|---|
| `analyze <游戏目录>` | 任意 | 检测线性机制（自带入口优先）、**导航层调度器**、链式路由文件，统计场景候选 |
| `lint <游戏目录> [--chain F] [--table] [--json]` | 已有补丁（链式 / 表驱动） | 链式：幽灵 flag / 编号错位 / 日期算术 / 重复块 / 钩子覆盖；表驱动：表项存在性 / 完成 flag 真实性 / 出口覆盖 / 编号回退 / 表外漏排 |
| `add <游戏目录>` | 纯沙盒（无调度器、无既有链） | 生成 `game/zzz_linear_mode.rpy` 补丁 |
| `modify <游戏目录>` | 自带事件表 | 校验完整性、导出 CSV、`--append-new` 追加遗漏 |

```bash
python renpy-tools-cli.py linear analyze MyGame-1.0-pc
python renpy-tools-cli.py linear lint MyGame-1.0-pc --chain game/linearstuff.rpy
python renpy-tools-cli.py linear lint MyGame-1.0-pc            # 自动识别链式 / 顺序表
python renpy-tools-cli.py linear lint MyGame-1.0-pc --table    # 强制按 LIN_ORDER/LM_STORY 校验
python renpy-tools-cli.py linear add MyGame-1.0-pc --min-says 4
python renpy-tools-cli.py linear modify MyGame-1.0-pc --csv events.csv --append-new
```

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
