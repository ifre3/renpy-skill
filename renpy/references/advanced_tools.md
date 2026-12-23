# Ren'Py 工程进阶工具速查

> rpyc 反编译 / rpa 解包的工具选型、版本坑、场景命令已统一收在 [player_tools.md](player_tools.md)，本文件不重复；反编译另可用已装的 **renpy-script-decompile** 技能。

## 必要提示（先看这里）

- **有源码改字体**：优先改 `gui.rpy` 的 `gui.text_font` 等 `gui.*_font` 变量（方法 1），或跑子命令 `fonts` / `fontcheck` 用内置工具接入。
- **不改原脚本做汉化换字体**：用 `config.font_replacement_map`（方法 2），**值必须是 `(字体路径, bold, italic)` 三元组，不能写裸字符串**（lint 查不出，首次渲染必崩 `ValueError`）。**不要顺手写 `config.language = ...`**——那会锁死语言让玩家切不动语言（见 [renpy_gotchas.md](renpy_gotchas.md)）。
- **字体放在哪**：`game/fonts/`（或翻译专用 `game/tl/<lang>/fonts/`）；`.rpy` 里写相对 `game/` 的路径如 `"fonts/NotoSansSC-Regular.otf"`。
- **方法 2 最大盲区**：游戏自己在 say/preferences 里写了 `font persistent.xxx`（无障碍字体机制）时，它的优先级高于 translate style 覆盖，表现为「按钮正常、对白异常」；用 `check_fonts.py` 查，解法是改成按 `_preferences.language` 分支的表达式。
- **补丁加载优先级**：`game/` 松散 `.rpy` > `.rpyc` > `.rpa` 内部文件。汉化/Mod 补丁直接放松散 `.rpy` 进 `game/` 即可，删文件即还原，不用重打包 rpa。
- **下载/打包卡住**：SDK 不静默下载（须用户同意）；镜像与代理链接时效极短，直接看第三节精简原则，别抄网上已死的 `mirror.ghproxy.com` / `hub.fastgit.xyz`。

---

## 一、字体修改完全指南

### 方法 1：最基础 — 改 gui.rpy（有源码时）

改 `gui.rpy` 中的字体变量（文件放 `game/fonts/`）：

```renpy
define gui.text_font = "fonts/NotoSansSC-Regular.otf"
define gui.name_text_font = "fonts/NotoSansSC-Bold.otf"
define gui.interface_text_font = "fonts/NotoSansSC-Regular.otf"
define gui.button_text_font = "fonts/NotoSansSC-Regular.otf"
define gui.choice_button_text_font = "fonts/NotoSansSC-Regular.otf"
```

### 方法 2：通过 translate + style 全局替换（汉化时常用）

新建 `game/font_patch.rpy`（无需改原脚本）。两种写法可单独或一起用：

```renpy
init 200 python:
    # 方式一：config.font_replacement_map 劫持字体（键与值均为三元组！）
    # 不要写 config.language = ...（会锁死语言，见 renpy_gotchas.md）
    for _b in (False, True):
        for _i in (False, True):
            config.font_replacement_map["DejaVuSans.ttf", _b, _i] = ("fonts/ch.ttf", _b, _i)

# 方式二：translate block 覆盖目标语言的默认 style 与 gui 字体变量
translate chinese style default:
    font "fonts/ch.ttf"

translate chinese python:
    gui.text_font = gui.name_text_font = gui.interface_text_font = "fonts/ch.ttf"
    gui.button_text_font = gui.glyph_font = "fonts/ch.ttf"
```

**原理**：`font_replacement_map` 让引擎加载指定字体时无感替换成新字体，同时覆盖 style、gui 偏好和 `{font=...}` 标签；三元组后两项照抄原粗斜体标志可保留粗斜体语义。`.ttc` 极少数环境不兼容，备选 `simhei.ttf`。

> ⚠️ **方法 2 的边界（AfterDark 0.26 实测）**：若游戏自己在 say/preferences 屏里写了 `font persistent.xxx`（无障碍字体机制、显示时求值），它的优先级**高于** translate style/python 覆盖——表现为「按钮正常、对白异常」。`check_fonts.py` 会检测这种机制并预警；解法是把该行表达式改成语言感知：`font ("Fonts/SourceHanSansLite.ttf" if _preferences.language == "schinese" else persistent.pref_text_font)`。

### 方法 3：语言实时切换字体（用户可选字体）

用 `gui.preference("font", None)` 绑定用户字体偏好，在 `preferences` 屏用 `gui.SetPreference("font", ...)` 切换：

```renpy
init python:
    gui.text_font = gui.name_text_font = gui.interface_text_font = gui.preference("font", None)
# preferences 屏里：
# textbutton _("默认字体") action gui.SetPreference("font", None)
# textbutton "霞鹜文楷" action gui.SetPreference("font", "fonts/LXGWWenKai-Regular.ttf")
```

### 方法 4：语言切换时联动字体

切语言时同时 `gui.SetPreference` 改字体，英文传 `None` 恢复默认：

```renpy
textbutton "简体中文" action [Language("schinese"), gui.SetPreference("font", "fonts/NotoSansSC-Regular.otf")]
textbutton "English" action [Language(None), gui.SetPreference("font", None)]
```

### 字体文件放在哪

- 常规放 `game/fonts/`；翻译专用字体也可放 `game/tl/<lang>/fonts/`。代码里路径均相对 `game/` 写 `fonts/xxx.ttf`。
- 推荐免费可商用 CJK 字体：Noto Sans/Serif SC（思源黑体/宋体同源，SIL OFL，Google Fonts / GitHub adobe-fonts）、霞鹜文楷（楷体，GitHub lxgw）。商用前核对各自协议。

### 字号与排版（字体大小范畴）

字号/行距/说框宽度/描边见 [typography.md](typography.md) 与 [renpy_gotchas.md](renpy_gotchas.md)「UI 微调」节。

---

## 二、RPA 与补丁投放的关键结论

工具命令见 [player_tools.md](player_tools.md)，这里只留加载优先级结论：

- Ren'Py 加载时**松散文件优先于归档**：`game/` 下同名 `.rpy` 覆盖 `.rpyc`，`.rpa` 内文件优先级最低。
- 做汉化/Mod 补丁**无需重新打包**：把修改的 `.rpy` 放进 `game/` 即生效，删除即还原。
- 部分游戏 RPA 用自定义密钥（非默认 `0xDEADBEEF`），解包失败先查密钥而不是怀疑文件损坏。

**授权提醒**：解包/反编译仅限已授权场景；字体商用前核对协议（Noto/思源 SIL OFL 可商用）。

---

## 三、下载加速与国内镜像原则（镜像时效极短，只记入口与改法）

具体第三方加速代理存活期很短，本文件不维护大段固定 URL 清单；需要时按下面原则配置：

- **SDK 来源**：官网 `https://www.renpy.org/latest.html`（版本列表 `release_list.html`）或 GitHub `renpy/renpy` Releases。GitHub 直连慢时，用 `https://` 前缀式加速代理（实例列表查聚合页 `https://ghproxy.link`），或改用 Watt Toolkit 本地加速。**已失效别用**：`mirror.ghproxy.com`、`hub.fastgit.xyz`。
- **Gradle 下载卡死**（Android 打包最常见）：
  - Wrapper 下载地址改腾讯云镜像 `https://mirrors.cloud.tencent.com/gradle/`（改项目 `gradle/wrapper/gradle-wrapper.properties` 的 `distributionUrl`，版本号必须与 Ren'Py 当前要求一致，别硬抄旧版本号）。
  - Maven 依赖仓库在 `repositories {}`（以及新版 Gradle 的 `pluginManagement.repositories`）里把阿里云镜像 `https://maven.aliyun.com/repository/google`、`.../public`、`.../gradle-plugin` 放在 `google()`、`mavenCentral()` **之前**。位置在 Ren'Py SDK 的 `rapt/` 或构建目录下的 `build.gradle` / `settings.gradle(.kts)`，也可写 `%USERPROFILE%\.gradle\init.gradle` 全局注入（注意 `pluginManagement` 仍需单独覆盖）。
  - 也可手动预下 Gradle zip 放进 `%USERPROFILE%\.gradle\wrapper\dists\` 对应目录跳过下载。
- **pip 临时走国内源**：`pip install -i https://pypi.tuna.tsinghua.edu.cn/simple <包名>`（清华或阿里云源均可，无须改全局配置）。
- **Web 打包**：需额外拉 emscripten 工具链，同样走 GitHub 加速或预下载；Windows 打包纯本地最快。首次 Android 打包耗时很长属正常现象，不要中途强杀。
