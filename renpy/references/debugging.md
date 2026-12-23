# Ren'Py 排错 & 调试速查

> 通用 Python 异常（IndexError/NameError/TypeError/KeyError 等）直接判读 traceback 即可，不列对照表；
> Ren'Py 特有报错与版本坑见 [renpy_gotchas.md](renpy_gotchas.md)，汉化崩溃分类见 `scripts/checks/tl_check.py` 的三级报告。
> lint 执行走 `scripts/sdk/cli.py <项目> lint`（或 SDK `renpy.exe <项目> lint --quit`，CI 直出退出码）。

## 必要提示（先看这里，日常排查读本节即可）

- **第一步永远是找文件证据**：崩溃读 `game/traceback.txt` 与 `game/errors.txt`（发行版玩家机器上也在）；运行日志读 `%APPDATA%\RenPy\<游戏名>\log.txt`；存档问题去同目录 `saves/`（或游戏根 `saves/`）排查。
- **开发模式开关**：`define config.developer = True`（发布前必须关）。调试快捷键：Shift+D 开发者菜单（跳 label/改变量/开关 screen）、Shift+O 控制台、Shift+R 重载脚本、Shift+E 看异常、Shift+I 看鼠标下元素位置大小、Shift+H 隐藏全部界面查遮挡、Shift+Y 变量查看器。
- **开发期追踪手段**（AI 直接写，不用查语法）：`$ renpy.pause()` 卡住；`init python: renpy.watch("var")` 追踪变量；`$ renpy.log("...")` 写进 log.txt；`$ raise Exception(...)` 强制中断；控制台里 `renpy.jump(...)` / `renpy.show_screen(...)` / `renpy.full_restart()` / `renpy.get_screen("say")` 均可直接用。
- **完全定位不到范围**：复制一份项目副本删一半 `.rpy` 做二分法隔离（逻辑复杂的老项目最有效）。
- **两条铁律**：开发期开启 `rollback_enabled` 让序列化/回滚问题尽早暴露；发布版容错配置（第九节）**严禁在开发调试期开启**，会吞掉真 bug。
- **与 `renpy_gotchas.md` 分工**：`config.default_language` 锁语言、`default` vs `$`、旧存档 `NameError`、7.x/8.x API 差异等版本与语言坑都在 `renpy_gotchas.md`。

---

## 一、运行时调试（Shift+ 快捷键）

常用快捷键与控制台命令已并入顶部必要提示。开发者菜单（Shift+D）最高频三项：交互目录（跳任意 label）、修改变量（跑任意 Python 语句）、打开/关闭屏幕（查 UI 遮挡）。`Ctrl+Shift+D` 在启动时进入开发者模式，用于 init 阶段就崩的情况。

---

## 二、控制台（Shift+O）常用调试语句

除顶部列出的跳转/屏幕操作外，查已注册图片名用 `renpy.game.script.namemap.keys()`，手动清图像缓存用 `renpy.free_memory()`。

---

## 三、运行时断点与追踪

用 `$ renpy.pause()` 暂停时若无控制台窗口，优先看 `log.txt` 与 `traceback.txt`，或改用 `renpy.watch()` 把变量变化写进 `%APPDATA%\RenPy\<游戏名>\log.txt`。

---

## 四、常见 Bug 分类速查

### 4.1 启动时崩溃 / 白屏

排查顺序：错误弹窗 → `game/traceback.txt` → `log.txt` → `lint`。常见原因：`init python` 块异常、图片路径/大小写错、字体缺失、screen 语法错、import 失败。

- **init 阶段异常不再有 Ignore（8.6.2+）**：异常屏只给 Rollback/Reload 一类选项，因为忽略会让游戏停在半初始化状态、后面连锁报错。确实要强行越过：`define config.init_exception_ignore = True`；修完记得删掉。
- **中文报错可读（8.6+）**：错误屏改用文泉驿微米黑，CJK 不再方块——8.5 及更早遇到乱码/方块是引擎错误屏字体，不是游戏字体配置问题。

### 4.2 变量不起作用 / 读档后值不对

1. 用了 `$ score = 0` 而不是 `default score = 0` → `$` 赋值运行时生效，读档后不还原；初始值必须用 `default`。
2. 函数里改全局变量没写 `global score` 或没走 `store.score`。
3. 同一周目读档丢失 → 检查是否自动存档覆盖了手动存档。
4. 浮点偏好值用 `==` 比较 → 改用 `abs(a - b) < 0.001`。

### 4.3 图片显示问题

排查：image 名冲突（lint 报）→ `game/images/` 实际文件名 → **大小写**（`Bg_Room.png` ≠ `bg_room.png`）→ 格式（png/jpg/webp，不支持 bmp/gif）→ 尺寸（>4096x4096 部分显卡不支持）。图片命名统一小写加下划线。

### 4.4 界面问题（按钮无反应/布局错位）

用 Shift+I 看实际位置大小、Shift+H 查遮挡；确认 action 是 `Function` 还是 `Jump`；注意 `xalign` 0.0=左/0.5=中/1.0=右，`frame` 未给 `xsize/ysize` 且子内容为空时不显示，`sensitive False` 按钮变灰但位置仍在。

### 4.5 翻译 / 文本问题

部分没翻译先重新生成 strings 并跑 `tlcoverage`；乱码查 `.rpy` 是否 UTF-8 without BOM；强制刷新翻译 `$ renpy.reload_translation()`。

### 4.6 存档问题

1. 存了不可序列化对象（lambda、screen、文件句柄）→ 报错栈会指向 pickle 序列化阶段。
2. 存档损坏 → 移走对应存档文件验证。
3. 跨版本迁移规则（幂等、双回调挂点）见 [renpy_gotchas.md](renpy_gotchas.md)「存档兼容」节。

---

## 五、Log 文件查阅

- `log.txt`：`%APPDATA%\RenPy\<游戏名>\`，含 `renpy.log()` 输出。
- `traceback.txt` / `errors.txt`：游戏目录 `game/` 下，分别是致命错误调用栈与非致命错误收集。
- 快速读末尾：`Get-Content "$env:APPDATA\RenPy\游戏名\log.txt" -Tail 80`。

---

## 六、报错判读：唯二值得记的引擎特有行为

- `IOError: Couldn't find file 'xxx'` 一律是**资源路径/大小写**问题（Ren'Py 路径大小写敏感，`Bg_Room.png` ≠ `bg_room.png`）。
- 致命错误的 traceback 除错误弹窗外，还会落在 `game/traceback.txt` 与 `game/errors.txt`，发行版玩家机器上也能拿到。
- exe 一闪就没但**没有** `traceback.txt` 时，先看 [renpy_gotchas.md](renpy_gotchas.md)「exe『打不开/一闪就没』」节（遗留调试钩子 vs 外部杀进程）。

---

## 七、终极武器：二分法隔离

在**项目副本**里每次删一半 `.rpy` 看 bug 是否复现，收敛到具体文件后再对代码块二分。删的是副本不是原目录；优先怀疑最近新增或报过错位置附近的补丁文件。

---

## 八、预防性设置（开发期，让 bug 尽早暴露）

开发期开启：`config.developer = True`（开发者菜单与 Shift 快捷键的前提）、`config.rollback_enabled = True`；按需加 `config.debug_sound = True`、`config.debug_image_cache = True`。发布前全部关掉。

---

## 九、发布版容错配置（发行期兜底，调试期禁用）

与第八节相反：开发期**暴露**错误，发行期**兜底**。配置项已在 Ren'Py 8.5.3 / 8.6.2 源码校对。

```renpy
init python:
    # 1. 异常处理：返回 True = 已处理不弹错误屏（会掩盖 bug，开发期严禁启用！）
    def _release_handler(*args):
        if any(p in str(args[0]) for p in ("NameError", "KeyError", "IndexError")):
            renpy.log("release handled: %r" % (args[0],))  # 吞异常前必须先记 log
            renpy.notify("遇到小问题，已自动跳过。")
            return True
        return False
    # config.exception_handler = _release_handler

    # 2. 读档失败兜底（label 必须真实存在）
    config.load_failed_label = "load_failed"
    config.save_dump = True

    # 3. 缺失 label / 图片兜底（回调返回 None = 放弃兜底，走默认报错）
    config.missing_label_callback = lambda name: "missing_label"
    # config.missing_image_callback = lambda name: <可显示的 Image 或 None>

label load_failed:
    "存档版本过旧，无法读取，已返回主菜单。"
    jump start

label missing_label:
    "剧情跳转到了未完成的部分。"
    jump start
```

要点：
- `missing_label_callback` 返回的 label **必须真实存在**，否则二次崩。
- `config.exception_handler` 只在发布候选版按需开启，返回 True 前先 `renpy.log()` 留痕。
- 与 `config.developer = True` 互斥：开发期暴露，发行期兜底。
