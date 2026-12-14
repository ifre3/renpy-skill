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
cli.extract_strings("项目路径", "chinese", "out.json")        # 导出字符串为 JSON
cli.merge_strings("项目路径", "chinese", "translations.json") # 合并回项目
```

---

## 命令行入口

```bash
python cli.py "D:/my_game" lint --sdk "D:/renpy-sdk"
python cli.py "D:/my_game" run
python cli.py "D:/my_game" distribute
python cli.py "D:/my_game" translate chinese   # 翻译需要语言参数（extra 位置参数）
```

可用命令：`run | lint | compile | distribute | translate | android_build | web_build`
`--sdk` 可选；translate 需要 extra 位置参数指定语言；退出码透传子进程返回码。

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
