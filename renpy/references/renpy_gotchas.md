# Ren'Py 常见陷阱 & 最佳实践

> 经验性知识，不一定在官方文档或模型训练数据中覆盖；写游戏/改引擎行为时优先查这里。

## 必要提示（高频翻车点，先看这 10 条）

1. **字体方块两类**：没接中文字体或字体被静默回退 → 用 `config.font_replacement_map` 全局映射；已接字体但零星方框 → 字体 cmap 漏字，用 `patch_glyphs.py` 补字。**映射值必须是 `(字体, bold, italic)` 三元组，写裸字符串首次渲染必崩且 lint 不报**。
2. **默认语言**：首次启动设中文用 `define config.default_language = "schinese"`；写 `config.language` 会永久锁死语言、玩家切语言无效。语言按钮不会自动生成，要 `Language(...)` action。
3. **存档变量**：初始值用 `default` 不用 `$`；改 `default` 初值不影响已有存档；给旧存档新增 `default` 变量，旧存档加载后 screen 裸读会 `NameError`——用 `getattr(store, name, 默认值)` + `after_load` 补齐。
4. **版本兼容**：7.x 没有 `config.label_callbacks`（8.0+），7.x 只有 `config.label_callback`；`config.label_callbacks` 不存在时抛的是 `Exception` 不是 `AttributeError`。7.x 补丁验证用游戏自带 `lib/windows-x86_64/python.exe` 跑 `lint` 和 `test`。
5. **缩进只数空格**：tab 不算缩进，统一 4 空格；`[]` 插值里不支持算术表达式（`[a+1]` 会 `NameError`）。
6. **静态收集不到的文本**：运行时 `+` 拼接字符串、`renpy.say(None, ...)` / `notify` 拼接不会被翻译收集器抓到；用 `_()` + 全大写占位符（`.replace("[NAME]", name)`），且别在 `init python` 里调 `_()`。
7. **译文改了不生效**：优先加载旧 `.rpyc` 或 `game/cache/` 缓存；清 `tl/` 下 `.rpyc` 和 `game/cache/`。注意 `.rpyc` 在重编译前是误改译文的唯一恢复源——**批量改译文前先备份，误改后别启动游戏**。
8. **汉化运行时崩**：`%` 格式串（`100%` 未转义成 `%%`、`%(名)啊` 丢 `s`、`%(变量)s` 被翻译）→ `tl_check.py --fix`；`[变量]` 被翻译成中文变量名 → `KeyError`。
9. **SL2 / 界面**：`bar value` 必须是 `BarValue` 对象不是整数；`imagebutton` 的 `idle/hover` 要图片名不是路径；`style_prefix` 只作用直接子元素；`xalign` 和 `offset` 混用会双重偏移。
10. **美术字不是文本**：花体横幅（星期/章节标题）常是烧死在 PNG 里的图，`strings` 翻了也没用——先查是不是图片（见下文花体横幅节，图片替换默认不做，需用户授权）。

---

## 图片资源

- 图片放入 `game/images/` 自动注册，无需 `image` 语句；命名影响 tag/attribute：`eileen happy.png` → `show eileen happy`。
- 同一 tag 的 `show` 替换旧图，`scene` 清除所有图片。

## 字体

- 中文字体文件通常 10–20MB，注意分销体积；商用核对授权（Noto/思源为 SIL OFL）。
- 字体缺失时 Ren'Py **静默回退**到默认字体，不报错，结果全是方块；接字体后看设置界面与正文实跑确认，不只看 lint。

## UI 微调（字号/位置/文本框）

常规 style/screen 语法 AI 直接写即可，这里只收会翻车的点。数值与片段见 [typography.md](typography.md)：

- **gui.rpy 双层结构**：`define gui.text_size = 33` 是变量，style 里 `size gui.text_size` 引用它。改 style 写死数值会被 launcher「更改界面/重新生成 GUI」覆盖——**改别人的项目绝不点「重新生成 GUI」**（会整体重写 `gui.rpy`/`screens.rpy`，手工改动全丢）。
- **字号各处独立不联动**：`text_size`、`name_text_size`、`choice_button_text_size`、`button_text_size`、`history_text_size` 各是各的，先确认用户嫌哪一处小。
- **outline 不随字号缩放**：字号调大后 `outlines` 仍写死像素会比例失衡，同步改（参考：≤20 取 1，28–32 取 2–3，34+ 取 3–4）。
- **中文可读字号**：CJK 同号比拉丁显小，英文默认 22 对应中文建议 24+（正文 24–32）；DejaVuSans 无中文字形，只调字号不换字体仍是方块。
- **行距与每行字数**：中文 `line_spacing` 取字号 15%–20%；中文每行建议 30–38 字符以内，字号调大时同步看说框宽度够不够。
- **位置属性别混用**：`xalign/yalign` 是 pos+anchor 联动；`offset` 是布局后的像素平移；`anchor (0.5, 1.0)` 与 `xalign 0.5` 混用会双重偏移。文本框尺寸/位置改 `gui.textbox_*` 变量。
- **改发行版不解包**：新建 `game/zz_override.rpy`（文件名靠后后加载，覆盖先前 style 属性）直接写 `style say_dialogue:` / `style window:` 覆盖即可。

## 缩进

- Ren'Py 缩进**只按空格计数**（lexer `lstrip(" ")`），tab 不计入宽度，混用报 `Indentation mismatch` 或 `SyntaxError`；统一 4 空格。

## 变量作用域

- `define` = 常量（每次启动重算，不入档）；`default` = 入档变量。
- 改 `default` 初值不影响旧存档；删 `default` 变量会让引用它的旧存档报错。
- `python:` 块中改全局变量用 `store.var_name` 或 `globals()["var_name"]`。

## 存档兼容

- 迁移挂点（8.5+）：`config.after_load_callbacks`（读档后做实际数据补齐）、`config.before_load_callbacks`（读档前，适合提示）。也可用 `label after_load:`（记得 `return`）。
- **回滚到迁移前旧存档会再次触发迁移代码** → 迁移逻辑必须**幂等**（先判 `hasattr` 或版本号再写）。
- 版本号拆成 int 元组比较，别用字符串比（`"0.10" < "0.9"` 字典序为 True）；迁移别用 `exec()` 执行字符串。

## Screen 刷新

- screen 每帧刷新多次：Python 块里别做循环/文件 IO/重计算，复杂计算放 label 里算好让 screen 只读。

## Character 全参

`Character()` 除名字、`color`、`image` 外常用参数：`who_font` / `what_font`（字体）、`what_size`（字号）、`what_outlines`（描边）、`show_side_image`（侧立绘 `Image(..., xalign=, yalign=)`）、`ctc`（继续指示器）、`callback`（回调）。按需查参数名，不必背全表。

## label / jump / call

- `jump` 不返回；`call` 配 `return` 回到调用点；`show screen` 跨 label 跳转后可能要手动 `hide screen`。

## 屏幕语言 (SL2) 常见坑

- `bar` 的 `value` 必须是 `BarValue` 子类（`AnimatedValue`、`FieldValue` 等），不是整数。
- `viewport` 滚动属性用 `side_xscroll` / `side_yscroll`（配 `side_` 前缀子元素）。
- `imagebutton` 的 `idle`/`hover` 必须是图片名，不是文件路径。
- `style_prefix` 只影响直接子元素，不影响孙元素。

## 汉化实战陷阱（2026-09 LostInYou 项目验证）

### 中文显示方块 → font_replacement_map 全局映射
游戏自带字体（手写体/漫画体/DejaVuSans）不含中文字形，逐个改 `Character(who_font=...)` 会被 `{font=...}` 标签和 gui 偏好绕过去。用全局映射（`init python` 里遍历原字体名与 `bold/italic` 布尔组合，写 `config.font_replacement_map[(_f, _b, _i)] = ("fonts/msyh.ttc", _b, _i)`）。`.ttc` 极少数情况不兼容，备选 `simhei.ttf`。

> ⚠️ **值必须是三元组，不是字符串**（2026-10-11 Dissonance 0.14 主菜单崩溃实录）：
> 引擎 `get_font()` 里直接 `fn, bold, italics = font_replacement_map.get(t, t)` 三元解包。写成裸字符串 `"fonts/msyh.ttc"` 时按字符解包，在**首次渲染文字**时抛 `ValueError: too many values to unpack (expected 3)`。**lint 完全查不出**（渲染期而非解析期）。
> 判读线索：traceback 末尾停在 `text.py → glyphs → font.py → get_font`。

### 花体 UI 横幅没翻译？先查它是不是美术图，不是文本（2026-12-06 AfterDark 0.26 实测）
玩家说「MONDAY 星期横幅没翻译」，实际是 `show monday onlayer date` 显示的烘焙 PNG（`images/Overlays/Monday.png` 等），不经过翻译系统，改 `strings.rpy` 无效。

**判定流程**（三层递进，别一上来改 strings）：
1. 搜 `show <tag>` 调用点，确认参数是图像 tag 还是字符串。
2. 查源码 `image <tag>` 与 `game/images/` 同名文件；查不到可能在 `.rpa` 里（用 `player_tools.md` 的 RPA 盘点工具查索引确认，无需手写 pickle 解包脚本）。
3. 确认是 PNG 后三选一：① 保留原文（星期/高认知词通常最优）；② 用户明确授权后替换图片（走 [image_text_translation.md](image_text_translation.md) 授权门），以**同名松散文件**放回 `game/images/` 覆盖（磁盘文件优先于 rpa，实跑验证）；③ 重写为文本渲染（改 screen 逻辑，更新易冲突，不建议）。

另注：`Day [totaldays]` 这类走 `_()` 的 HUD 文本归翻译系统管，别与美术横幅混淆。

### 设默认语言用 `config.default_language`，别用 `config.language`（2026-10-11 Dissonance 0.14 实测）
`config.language` 在 `_init_language()` 中优先级高于 `_preferences.language`：设了它，玩家切 English 后下次启动又被拉回中文（永久锁死）。
正确写法：`define config.default_language = "schinese"`（只在首次无偏好时播种默认语言）。

> 独立问题：**语言切换按钮不会自动生成**。要在偏好屏里自己写 `Language("schinese")` 和 `Language(None)` 的 `textbutton`。自检跑 `scripts/checks/check_i18n.py <项目>`（或子命令 `langcheck`），它会分别报告 `config.language` 赋值处数与 `Language()` 入口数。

### Ren'Py 8 兼容性：get_size() 返回 float
Ren'Py 8（Py3）`renpy.render(...).get_size()` 返回 **float**，直接喂给 `random.randint()` 等只收 int 的 API 会 `TypeError: 'float' object cannot be interpreted as an integer`。先 `int()` 取整再用。

### 动态拼接字符串无法被静态翻译收集
`renpy.say(None, "..." + name + "...")` 这类运行时拼接扫不进翻译收集器。修法：

1. 源码侧 `_()` 包完整句，变量换成全大写占位符，运行时 `.replace` 回填（占位符全大写避免与 `[插值]`/`{标签}` 冲突）：
   `renpy.say(None, _("Your affection with [CHARACTER] increased by [VALUE]").replace("[CHARACTER]", name).replace("[VALUE]", str(v)))`
2. 在 `game/tl/<lang>/` 写 `translate schinese strings:`，`old`/`new` 里保留同样的大写占位符。

注意 `_()` 依赖翻译已加载，`init python` 阶段可能取不到——放 label/screen 运行期调用。

### .rpyc 是译文的恢复源
`game/tl/<lang>/*.rpy` 被误改/清空后，只要**还没跑过游戏或 lint**，对应 `.rpyc` 的 slot1 里存着上次编译的完整译文 AST，可恢复；一旦重编译就被覆盖。所以：**批量改译文前先备份，误改后第一件事是别启动游戏**。反序列化细节见 **renpy-script-decompile** 技能。

### 改了 tl/*.rpy 游戏仍显示旧译文 → 翻译缓存
引擎优先加载已编译 `.rpyc`，部分发行版/工具链下 `.rpy` 时间戳刷新不触发重编译（尤其 `game/` 打包在 `.rpa` 里或只回填了 `.rpy`）。清两级缓存再启动：

```powershell
Remove-Item "game\tl\*.rpyc" -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item "game\cache" -Recurse -Force -ErrorAction SilentlyContinue
```

`game/cache/` 是截图/字体渲染缓存，删了自动重建。删 `.rpyc` 前确认 `.rpy` 是好的。

### exe「打不开/一闪就没」→ 排查遗留调试钩子
能加载完脚本却随即退出且无 `traceback.txt`：先查 `game/` 有没有上一轮调试留下的自动退出钩子（如 `zz_debug.rpy` 在首帧 `config.start_interact_callbacks` 里截图失败后 `renpy.quit()`——首帧没画出来时 screenshot 报 `'Interface' object has no attribute 'surftree'` 是次生错误）。排查时 `.rpy` 和 `.rpyc` **一起移走**备份到 `game/` 外。

判定是否真崩：查 Windows 应用事件日志（事件 ID 1000/1001，`Get-WinEvent -FilterHashtable @{LogName='Application'; Id=1000,1001}`）有无该 exe 记录；无记录说明进程是被外部作业对象/父进程退出带走的，不是游戏崩溃。

### 机翻弄坏 %(...)s 格式串 → ValueError 秒崩
引擎对每条 Say 执行 `what % tag_quoting_dict`，译文里任何裸 `%` 都会崩 `ValueError: unsupported format character`。三种典型损坏：`%(player_name)啊`（丢 `s`）、`%(玩家名字)s`（变量名被翻译）、`100%都`（裸 `%` 未写 `%%`）。同类还有 `[name]→[名字]`（插值变量名被翻 → `KeyError`）和 `{#month_short}` 被改写。全量扫描与修复：`tlcheck`（`scripts/checks/tl_check.py <项目> --lang schinese --fix`），跑 `--fix` 前确保有 `.bak` 备份。`{i}{/i}` 丢失只丢样式不崩，可留人工决定。

### 发行版自带 7.4.8：别用 8.x 专属 API（2026-10 SenseiOvernight 验证）
旧作自带 7.4.8 没有 `config.label_callbacks`（8.0+ 列表），访问直接抛 `Exception: ... is not a known configuration variable.` 崩在 init；7.x 只有单数 `config.label_callback`（签名同为 `(label, abnormal)`）。兼容写法注意：**这里要 catch `Exception` 而不是只 catch `AttributeError`**（`defaultstore.__getattr__` 抛的就是 `Exception`）：

```renpy
init python:
    try:
        config.label_callbacks.append(cb)   # 8.0+
    except Exception:
        config.label_callback = cb          # 7.x
```

连带坑（同一类版本差异）：
- **label 回调在 init 阶段就会被触发**（`gui.init()` → `_style_reset`），那时 `default` 变量尚未建立，回调里裸读 store 变量会 `AttributeError`——回调内一律 `getattr(store, "name", 默认值)` 并整体 try。
- **`[]` 插值不支持算术表达式**：`"[a+1]"` 报 `NameError: Name 'a+1' is not defined.`。先算好赋给变量再插值，或直接 `text ("" + str(a+1))`。

用游戏自带引擎就地验证（无需装 SDK）：

```powershell
# 在 <游戏根目录> 下；把 <启动>.py 换成游戏根实际的启动 .py 文件名
./lib/windows-x86_64/python.exe <启动>.py . lint
$env:SDL_VIDEODRIVER="windows"; ./lib/windows-x86_64/python.exe <启动>.py . test <用例名>
```

`test` 必须显式指定 `SDL_VIDEODRIVER=windows`，否则 SDL 退回 dummy 驱动报 `OpenGL support is either not configured...`（那是环境问题不是游戏 bug）。

### 补丁给旧存档新增 default 变量 → 运行中 NameError（2026-10 SenseiOvernight 同日二次验证）
补丁新增 `default` 变量后，载入补丁之前的旧存档会 `NameError`（7.4.8 `set_default` 受 `ever_been_changed` 影响），且挂在 `config.overlay_screens` 的 screen 每个 interact 都求值，必在剧情中途炸。三层防御：

1. 读 store 变量统一封装安全读取：`getattr(renpy.store, name, 默认值)`，别裸读。
2. 用 `config.after_load_callbacks.append(ensure_defaults)` 在读档后显式补齐缺失变量。
3. screen 名与 store 变量名不要同名（如 `screen lm_overlay` 配 `default lm_overlay` 会名字纠缠）。

`VariableInputValue("x")` 的 `get_text()` 直接读 `globals()[variable]`，变量缺失抛 `KeyError`——渲染前先给 store 兜底赋值；`ToggleVariable` 同理，不稳时自写 toggle 函数。

**发行前复现手法**：testcase 里 `$ renpy.store.__dict__.pop("变量", None)` 删掉变量再 `show_screen`，无需真找旧存档即可重现。
