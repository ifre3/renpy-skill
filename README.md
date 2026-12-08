# renpy-skill

给AI Agent 的 Ren'Py 技能包覆盖常见功能：
工具链（lint / 编译 / 打包 / 翻译 / 结构分析）
玩家侧（解包 / 解锁画廊 / 汉化 / 作弊补丁）与排错等等。

> 2026-10-03 起由 renpy-dev + renpy-user 双技能合并为单技能，消除触发词打架与双向指针；旧路径引用已全部修复。
> 2026-10-05 `scripts/` 下 8 个分组目录与 4 个说明文件由中文名改为 ASCII，macOS 的 NFD 归一化问题根治。
> 2026-10-06 检查器契约层（`BaseChecker`）+ 门面注册表落地，只读检查器全部归位 `checks/`，同类多入口脚本经评估不拆。

## 目录结构

| 路径 | 职责 |
|------|------|
| `renpy/SKILL.md` | 唯一入口：脚本速览、触发关键词、注意事项（含独有引擎版本边界）、references 分场景索引 |
| `renpy/scripts/` | 顶层仅统一门面 `renpy-tools-cli.py`（39 子命令 + all/list）与 rpyc 反编译兜底 `unrpyc.py`；9 个分组目录全 ASCII（`sdk` `checks` `translate` `polish` `names` `linear` `setup` `shared` `tests`），回归测试用例数唯一出处见 `renpy/scripts/README.md`「回归测试」节（含校验失败反馈重译、中文人名变体两步）。详见 `renpy/scripts/README.md` |
| `renpy/references/` | 20 个分场景参考：SDK 配置速查、工具包边界分级、剧本→脚本工作流、从零创作主线、译文润色；gotchas 陷阱库、非显性技巧、中文字号与排版、画廊/养成/性能预设、字体/rpyc/rpa 速查、汉化工作流、`config.replace_text` 钩子（无 tl 机翻的识别与拆除）、名字栏翻译（`{color=}` 标签须全串匹配）、汉化常见问题手册、tl 质检细则、玩家侧工具地图、解锁补丁、排错指南、沙盒/线性模式架构范式（双模式/线性链/事件追踪器）、社区经验学习台账（渠道/已验证经验/更新机制）；分类契约（分区轴/命名规则）见 `references/README.md` |
| `package.py` | 分发打包（纯标准库）：显式白名单 + 产物结构自检 + 可复现 sha256。**从仓库根跑** `python package.py` / `--check` |
| `LICENSE` | MIT。`renpy/scripts/README.md` 声称 MIT，仓库就得真有这个文件（由测试盯） |
| `cache/` | 本机留档区，**不属于技能、不进 git、不进分发包**（已写进 `.gitignore`）：同类开源工具参考包（AiNiee、Universal-RenPy-Walkthrough、RenPy-WTForge 等）、单次调研数据。**可随时删**，删后 URM / WTForge / Walkthrough 等参考按 `references/player_tools.md` 重新获取。 |
| `docs/` | 本机留档文档区（已写进 `.gitignore`）：评估/评审/筛查类一次性报告与维护指导，不进 git、不进分发包。 |

## 维护约定

1. **唯一入口**：`renpy/SKILL.md` 是唯一入口；references 分区轴与命名契约的唯一出处是 `renpy/references/README.md`。新增参考必须挂进入口索引，否则一致性测试会拦。
2. **收录判据**：新增知识先问「模型会不会闭眼写对？」会 → 不收录。只收模型记不全、易过时的内容，不搬教程与完整模板。
3. **人机分工**：模型擅长的不写脚本（traceback 判读、testcase 编写、直接写 .rpy）；确定性的检查、切批、回填交给脚本。
4. **唯一出处**：同一知识只在一处写全，其余位置只链接不复制正文。**数字同理**：回归用例总数的唯一权威出处 = `renpy/scripts/README.md`「回归测试」节，其余文档只链接（由 `test_count.py` 与 `test_repo_consistency.py` 守）。
5. **跨平台 ASCII**：`scripts/` 分组目录与 references 文件名全 ASCII（macOS NFD 归一化会让中文路径 import 失效）。
6. **过程文件区**：`tmp/`（一次性脚本/载荷/备份/日志）、`cache/`（本机留档）、`docs/`（本机留档文档：评估/评审/筛查类报告）与宿主会话残留目录不进 git、不进分发包；**分发白名单外的根目录与根文件必须在 `.gitignore` 声明或进 tracked 白名单**（由 `test_conventions.py` 守，只强制声明、不删文件）。
7. **写入安全与用户门**：写入类工具默认试运行、`--apply` 才落盘、首次 `.bak` fail-closed + 原子替换；术语表定稿前必须征求用户；SDK 缺失时给用户二选一，不静默下载也不静默跳过。
8. **依赖承诺**：默认路径零第三方依赖；可选依赖必须声明且缺失时降级并如实报告。当前仅 `requests`（仅 `autotranslate translate`）与 `openpyxl`（`make_glossary` 的 xlsx；缺失时默认路径降级只出 JSON + 警告，显式 `--xlsx` / `--finalize` 仍 fail-closed）。
9. **入口即路由**：`SKILL.md` 主表行 = 触发 + 命令 + 链接，论据与代码片段下沉 references；入口不放代码块。守结构不守字节——主表数据行 ≤ 26、description ≤ 220 字符（由 `test_conventions.py` 守）；体积随功能增长，不设硬预算。
10. **回归义务**：改完 `scripts/` 必跑 `cd renpy/scripts/tests && python -m unittest discover`；同步「回归测试」节总数与目录树分文件用例数。
11. **description 覆盖意图类别**：入口 description 覆盖意图类别（写游戏/汉化/打包/解包/排错），不穷举症状关键词。
12. **新增脚本入库 checklist**（2026-12-08）：新增 `scripts/` 下任何 `.py`，五处一起收口——① `scripts/README.md` 目录树 ② 分组 README（用法/边界） ③ `shared/tool_registry.py`（仅当需要 CLI 门面暴露） ④ CHANGELOG 一行 ⑤ 全量回归绿 + `python package.py --check`。目录树由 `test_repo_consistency.py` 双向钉住，其余四处靠本条自觉——半入库（磁盘有、文档无）就是从漏掉 ②③④ 开始的。
