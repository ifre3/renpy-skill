# SDK 配置 & CLI 参考

> 本文件与 `scripts/sdk/cli.py` 的**实际签名**对齐（2026-12-13）。
> 所有方法返回 `subprocess.CompletedProcess`（含 `.returncode` / `.stdout` / `.stderr`），不是 dict。
> 格式化展示用 `cli.format_result(result)`。

## SDK 路径检测

`cli.py` 通过 `scripts/sdk/sdk_common.py` 检测，按以下优先级确定 Ren'Py SDK 根目录：

0. **构造函数参数**
   ```python
   cli = RenPyCLI(sdk_path="D:/renpy-sdk")
   ```
1. **环境变量 `RENPY_SDK`**（最推荐）
   ```powershell
   $env:RENPY_SDK = "D:\renpy-sdk"   # 当前会话
   [Environment]::SetEnvironmentVariable("RENPY_SDK","D:\renpy-sdk","User")  # 永久
   ```
2. **向上查找** — 从脚本所在目录向上遍历，寻找含 `renpy.py` 的目录
3. **已知路径列表 `_KNOWN_SDK_PATHS`**（`sdk_common.py` 顶部，唯一维护点）
   ⚠️ 本机新装/升级 SDK 后在此追加一行即可，无需改检测逻辑。
4. **常见路径 fallback** — `~/renpy-sdk`

检测失败时抛出 `RuntimeError`，提示设置环境变量或修改 `_KNOWN_SDK_PATHS`。

---

## CLI 命令速查（与实际签名一致）

### 运行

```python
from cli import RenPyCLI
cli = RenPyCLI()

cli.run("项目路径")                    # 启动游戏 (renpy.py <basedir>)
cli.quit("项目路径")                   # 立即退出 (renpy.py <basedir> quit)
cli.rmpersistent("项目路径")           # 清除持久化数据（⚠️ 不可恢复）
```

### 检查 & 编译

```python
cli.lint("项目路径")                                # 检查脚本
cli.lint("项目路径", error_code=True)               # 失败时返回码非零
cli.lint("项目路径", filename="script.rpy")         # 只查单个文件
cli.lint("项目路径", all_problems=True)

cli.compile("项目路径")                             # 强制重编译；rpyc-only 项目默认拒绝（见下）
cli.compile("项目路径", keep_orphan_rpyc=True)      # 保留孤儿 .rpyc（也是 rpyc-only 项目的唯一放行方式）
```

### 打包 & 分发

```python
cli.distribute("项目路径")                          # 桌面版（Windows/macOS/Linux）
cli.distribute("项目路径", packagedest="D:/output") # 指定输出目录（注意参数名是 packagedest）
cli.distribute("项目路径", package=["pc", "mac"])

cli.android_build("项目路径")            # Android（耗时）
cli.web_build("项目路径")                # Web (HTML5)
```

### 多语言

```python
cli.translate("项目路径", "chinese")                          # 生成翻译模板
cli.translate("项目路径", "chinese", empty=True)              # 空模板
cli.translate("项目路径", "chinese", count=True)              # 只统计缺多少译文，不写文件
cli.extract_strings("项目路径", "chinese", "out.json")        # 导出字符串为 JSON
cli.merge_strings("项目路径", "chinese", "translations.json") # 合并回项目
```

`count=True` 对应 Ren'Py 原生 `translate <lang> --count`：不写文件，打一行
`<lang>: N missing dialogue translations, M missing string translations.`
——这是「官方口径还缺多少」的终验数字，收工时要求 dialogue 与 string 都是 0。

### 官方命令直用（本 skill 未包装，按需直接写命令行）

这几条不需要包装：一条命令、参数少、失败信息自己会说话。

```bash
# 导出全部对白清单 → <项目根>/dialogue.tab
# 列：Identifier / Character / Dialogue / Filename / Line Number / Ren'Py Script
# Identifier 就是 translate 块 id，与 game/tl/<lang>/*.rpy 的块头同源
renpy.py <项目> dialogue schinese
renpy.py <项目> dialogue schinese --strings     # 连 UI 字符串一起，第一列为空
renpy.py <项目> dialogue schinese --text        # 纯文本 dialogue.txt

# 把旧 .rpyc 备份进 old-game/ —— 改脚本或升级引擎前必跑（见下节）
renpy.py launcher update_old_game <项目>

# 跑 test / 自动化时隔离存档目录，不污染用户的 saves/
renpy.py <项目> test --savedir "%TEMP%/renpy-saves-test"

# 直接跳到某个 label 验证，不用从头点
renpy.py <项目> --warp <label>

# 给 call 补 from 子句（就地改 .rpy，官方无试运行，先自己备份）
renpy.py <项目> add_from
```

`dialogue.tab` 已接进 `untranslated`：项目根有它时自动报「清单里有、tl 里连块都没有」
的缺口（`--dialogue-tab` 指定路径，`--no-tab` 关闭）。只报告不判红——tab 反映生成
那一刻的脚本，源文改过会误报。

---

## 命令行入口

```bash
python cli.py "D:/my_game" lint --sdk "D:/renpy-sdk"
python cli.py "D:/my_game" run
python cli.py "D:/my_game" distribute
python cli.py "D:/my_game" translate chinese   # 翻译需要语言参数（extra 位置参数）
python cli.py "D:/my_game" translate chinese --count   # 只统计缺失（不写文件）
```

可用命令：`run | lint | compile | distribute | translate | android_build | web_build`
`--sdk` 可选；translate 需要 extra 位置参数指定语言；`--count` 仅 translate
（官方 --count）：不写文件，只打印缺多少 dialogue/string 译文；退出码透传子进程返回码。

---

## 8.6 起的行为差异（2026-12-13 在 8.5.3 / 8.6.2 上实测）

8.6 换到 SDL3，`lib/py3-*` 布局和 Python 3.12 没变；真正影响本 skill 的是这几条：

| 变化 | 8.5.3 | 8.6.2 | 本 skill 的处置 |
|------|-------|-------|-----------------|
| `renpy.exe --version` | `Ren'Py 8.5.3.26051504` | `8.6.2.26112614`（不再带前缀） | `lint_check.check_sdk_version` 的裸版本号 fallback 接得住；别按 `Ren'Py ` 前缀写新解析 |
| `--compile`（全局参数） | 只触发重编译 | **还会把没有同名 `.rpy` 的 `.rpyc` 改名 `.rpyc.bak`** | `compile` 命令两版都这样；`cli.compile()` 已加 rpyc-only 护栏。给受保护/rpyc-only 游戏下命令时别顺手加 `--compile` |
| 保留孤儿 rpyc | `--keep-orphan-rpyc` | 同名参数仍有效 | rpyc-only 项目确需编译时显式传 |
| `test` 跑完 | 留在游戏里 | 跑完即退出（`config.persist_after_tests` 默认 False） | 想跑完继续玩：`--persist`（8.6 新增）或设 config |
| test 过滤器层级 | `suite::case` | `suite.case`（`::` 报 DeprecationWarning） | 新 testcase 别再用 `::` |
| 安卓变体阈值 | 对角线 ≥6 英寸 = 平板 | ≥6.95 英寸 = 平板 | `patch_android_tablet.py` 改成按实际阈值匹配，两代都能打/还原 |
| 翻译 ID 摘要 | 只吃 Say；voice-only 块摘要为空 | voice-only 块把 voice 行计入 | 见 [translation_troubleshooting.md](translation_troubleshooting.md) 2.5；给 8.5 游戏生成 tl 优先用游戏自带引擎 |

> 其余差异（SDL3 / GLES3、性能、Live2D、shader GLSL、`blur` 虚拟像素、
> `config.say_layer` 默认 None、`test` 窗口固定）是运行时与画面行为，
> 静态检查与翻译管线不依赖；真碰到再按官方 incompatible changes 处理。

## 存档兼容：`old-game/` 与 `update_old_game`

官方文档（`doc/build.html` 的 *The Old-game Directory*）讲得很直白：`.rpyc` 里存着
**每行对白、每个场景的唯一 ID，存档靠这些 ID 认位置**。改过 `.rpy` 或用新 SDK 重编译后
ID 会变，旧存档就找不到位置——玩家侧表现为读档报错或剧情错位，开发者侧往往无感，
这正是它危险的地方。

维护方式：**改源脚本前 / 每次发布前**跑一次

```bash
renpy.py launcher update_old_game <项目>
```

它把当前 `.rpyc` 备份进 `old-game/`；`old-game/` 会被 `build.classify` 打进发布包
（`launcher/game/00build.rpy` 里 `("old-game/", None)`），引擎据此保住旧 ID。

- 分批发布（Patreon / EA）、多人协作改同一批 `.rpy` 的项目，每版都要跑。
- `old-game/` 只增不减，别手删——删了等于把旧存档的兼容路径一起删掉。
- 与汉化不冲突：汉化只动 `game/tl/`，不改源 `.rpyc` 的 ID；改的是源脚本才必须跑。

## 版本对锁：tl 由哪个引擎生成，就应和目标运行时一致

翻译 ID 是「翻译块的源码摘要」，摘要算法随引擎版本变（上表最后一行）。所以：

1. 项目自带引擎（`游戏根/lib/py3-*/python` + `renpy.py`）→ **优先用它**跑 `translate`，
   生成的 id 与玩家端运行时天然一致；
2. 只能借 SDK 时，**SDK 版本与游戏引擎版本对齐**（8.5 项目别用 8.6 SDK 重跑骨架）；
3. 已经跨版本重跑、译文成批变孤儿 → 先按 [tl_check.md](tl_check.md) 的 `--stale` 与
   [translation_troubleshooting.md](translation_troubleshooting.md) 2.5 分流，别当“源文改动”整批重译。

---

## 依赖

- Python 3.7+
- 无第三方包依赖（标准库 `subprocess` + `os`）
- 需要 Ren'Py SDK 已安装且路径可访问（见上方检测顺序）
