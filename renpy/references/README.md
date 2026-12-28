# references/ — 分类知识索引（INDEX）

这里是本技能所有参考文档的**分类总索引**。SKILL.md 是薄入口（只放场景路由、通用纪律、验收表），具体哪篇文档什么时候读，查本文件即可。每个文件只归一类；同一知识只在一处写全，别处链接过去。

## 1. 汉化与载荷

| 文件 | 什么时候读 / 内容 |
|------|------------------|
| [translation_workflow.md](translation_workflow.md) | **汉化主线唯一出处**：第 0 节跨会话账本契约、§2.5 术语判资格与一份 `glossary.json`、§3.0 开工一次确认门、§2.6 人名统一两步、§2.7 无源码 strings 收集法 |
| [translation_troubleshooting.md](translation_troubleshooting.md) | 汉化后切不到中文、语言按钮写死、整篇/零星方块、漏句等故障「现象→原因→修复」 |
| [replace_text_hook.md](replace_text_hook.md) | 没有 `tl/` 的中文游戏、`config.replace_text` 混淆载荷识别，以及「只拆引流、保住汉化」的拆除步骤 |

## 2. 质检、润色与一致性

| 文件 | 什么时候读 / 内容 |
|------|------------------|
| [tl_check.md](tl_check.md) | `tl_check.py` / `tlcheck` 的三级分级（崩溃/显示/提示）、`--fix`、`--score` MQM 与 `--lang-ratio` 分级细则唯一出处 |
| [translation_polish.md](translation_polish.md) | 润色与审稿两条极简链：按场景剧本块切批、润色判据与原文对照审稿、统一 autotranslate 回填、统一 state 账本与高频盲区经验 |
| [namebox_translation.md](namebox_translation.md) | 角色名字栏三类说话人机制与全串精确匹配、`Character("Name")` 漏译修复 |
| [image_text_translation.md](image_text_translation.md) | 图片烧录文字：默认只读盘点的授权门、`image_text.py` 工作流、检测判据与外部工具边界 |

## 3. 字体、排版与引擎行为

| 文件 | 什么时候读 / 内容 |
|------|------------------|
| [renpy_gotchas.md](renpy_gotchas.md) | 引擎行为陷阱：字体静默回退、缩进只数空格、`define` vs `default`、SL2 坑、`config.language` 锁死 |
| [typography.md](typography.md) | 中文字号/行距/outline 数值表与可复制 `gui.rpy` 片段（排版正文唯一出处） |
| [advanced_tools.md](advanced_tools.md) | 字体修改 4 法（含 `font_replacement_map` 三元组与语言联动）、RPA 覆盖优先级与国内镜像配置原则 |
| [snippets.md](snippets.md) | 非显性小机制速查（F2 热键、Scroll 三参、拖放契约、历史屏/侧头像） |

## 4. 写游戏与线性模式

| 文件 | 什么时候读 / 内容 |
|------|------------------|
| [game_creation_workflow.md](game_creation_workflow.md) | 从零做一个游戏的主线：立项确认 → 骨架 → 剧本落盘 → 占位资产 → 逐章验证 → 打包 |
| [text2script_workflow.md](text2script_workflow.md) | 把现成剧本转成 `.rpy` 的规范（先拆分剧本、逐批确认细节再写） |
| [gallery_and_stats.md](gallery_and_stats.md) | 画廊、养成数值、设置项实现与性能预设 |
| [sandbox_linear_design.md](sandbox_linear_design.md) | 沙盒/线性架构范式：自带入口铁律、双模式导航层接管、call 链边界、`lint` 证伪与 `trace` 实证、单人/后宫选项位 |

## 5. 玩家侧与解锁

| 文件 | 什么时候读 / 内容 |
|------|------------------|
| [player_tools.md](player_tools.md) | 解包/反编译/改存档/URM/攻略工具地图，玩家侧「改游戏」边界 |
| [unlock_patches.md](unlock_patches.md) | 解锁画廊（`_seen_ever`）、CG、回放的补丁全文与投放方式 |

## 6. 排错、SDK 与维护

| 文件 | 什么时候读 / 内容 |
|------|------------------|
| [debugging.md](debugging.md) | 崩溃 traceback/log 位置、开发期调试追踪与发布版容错配置（debugging 速查） |
| [sdk_config.md](sdk_config.md) | SDK 路径与配置、CLI 速查、7.x 旧引擎就地验证与 `old-game/`、8.6 行为差异 |
| [tools_boundaries.md](tools_boundaries.md) | 小工具 vs 重工作流定位分层、通用度与写入/下载边界、外部工具接入策略与引擎版本经验 |
| [community_playbook.md](community_playbook.md) | 社区经验学习台账：已验证渠道、经验收录判据与防过时机制 |

---

## 维护规则

1. **命名**：文件名用 ASCII 小写 + `[a-z0-9_]`（macOS NFD 兼容）；单工具细则可直接跟工具名对齐（如 `tl_check.md`）。
2. **登记**：新增参考在本文件对应分类加一行；SKILL.md 只在出现新「场景路由」时加路由行（本文件被 SKILL.md 链接，测试保证所有参考都能被索引到、无孤儿）。
3. **不写死计数**：用例数/子命令数/篇数一律不写进文档，需要时跑 `python scripts/renpy-tools-cli.py docs` 现算。
4. **顶部必要提示 + 只读所需节**：篇幅长的参考在顶部维护「必要提示 + 反查表（指向具体节号）」，AI 默认只读卡片与它要查的那一节，不通读全文。删减内容时：先查脚本/其它文档是否按节号或标题关键字引用（如 `2.5`、`§14`、`三·六`、`字体缺字`），被引用的节号与标题关键字保留；AI 本来就会的通用语法/模板、会过期的外部 URL 与手抄参数清单优先删。
