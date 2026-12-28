# Ren'Py 汉化常见问题手册

> 按「现象 → 原因 → 发现 → 修复」组织。**先看必要提示和症状反查表定位到节，只读那一节，不要通读**。
> 下文 `renpy-tools-cli.py` 指 `scripts/renpy-tools-cli.py`；各命令完整参数跑 `python scripts/renpy-tools-cli.py <子命令> --help` 或查 `scripts/INDEX.md`。

## 必要提示（先记这几条，再按症状查节）

1. **先确认走不走 `tl/`**：`game/tl/<lang>/` 根本不存在但游戏有中文 → 多半是第三方 `config.replace_text` 机翻载荷，查 `payloadscan` 与 [replace_text_hook.md](replace_text_hook.md)（拆引流必须保留钩子），本手册 `tl/` 分支不适用。
2. **「整篇没翻」和「零星没翻」分开查**：整篇没翻先查当前语言是不是 `schinese`（切语言按钮 / `_preferences.language`）、目录是不是 `game/tl/<语言码>/`、有没有 `_` 被遮蔽。**想默认中文写 `config.default_language`，别写死 `config.language`**（后者会让玩家永远切不回英文，详见 [renpy_gotchas.md](renpy_gotchas.md)）。
3. **三个高频隐形坑**：
   - `for _ in range(10):` 里的 `_` 会遮蔽翻译函数 `_(...)`（崩 TypeError 或静默失效）——改用 `i`。
   - `[name]` 插值结果默认不翻译，要翻写 `[name!t]`。
   - `Character("Name")` 与 `old` 匹配是**全串精确匹配**（大小写、空格、标点、`who_prefix/suffix` 都要一致）。
4. **「检查器全绿但满屏英文」**：多半是**整批源文件没生成 tl 文件**，`untranslated` 看不见——必跑 `tlcoverage` 和 `all`，别只看 `untranslated`。
5. **改原文后译文失效**：`translate` 块按原文摘要（hash）匹配，原文一改旧块成孤儿（`tlcheck --stale` 查）；升 8.6 后 voice-only 块 id 变化见 §2.5。生成骨架要用**游戏自带引擎或同版本 SDK**。
6. **方块两类分清**：整篇方块 = 字体没接/缺字体（§9.2）；只有个别次常用字方框但其余中文正常 = 字体子集漏字形（§9.3，跑 `fontcheck` + `patch_glyphs.py`，别换整句译文）。
7. **黄色下划线不是错误**：`config.developer = True` 时译文下的黄色下划线是「已翻译」开发标记，发布版不会出现。

> **症状 → 章节反查**：

| 症状 | 读哪节 |
|---|---|
| 游戏里全是原文 | §1（1.1 语言没切 / 1.2 目录结构 / 1.3 `_` 被遮蔽） |
| 部分文本翻了但没显示 | §2（2.1 `!t`、2.2 old 差异、2.3 Character vs strings、2.4 多余 `_()`、2.5 8.6 声音块） |
| 闪退 / 崩溃 | §3（3.1 int(None)、3.2 map 一次性、3.3 `_` 遮蔽） |
| UI 错乱 / `{tag}` 被破坏 | §4 |
| 角色名没翻 / 不一致 | §5 |
| 零散漏翻 / 整文件未译 | §6（6.6 整文件未译却报全绿、6.7 改原文后又变英文） |
| 译名不统一 | §7 |
| 生成模板/黄线/块格式 | §8 |
| 方块/缺字/编码/平台 | §9（9.3 字体缺字最易误判） |
| 不知道从哪开始查 | §10 排查流程 |
| 查工具子命令 | 附录 工具速查 |

---

## 1. 翻译完全不显示

### 1.1 游戏语言没切换到中文

**现象**：`game/tl/schinese/` 存在，游戏内仍全是原文。
**原因**：当前生效语言不是 `schinese`（Ren'Py 默认不加载翻译；语言存于 `_preferences.language` 并由语言按钮或启动逻辑设定），或用户写死了 `config.language` 导致状态混乱。
**发现**：查 `options.rpy` / `screens.rpy` 里的 `config.language` 赋值，跑 `langcheck`（或 `check_i18n.py`）看默认语言与 `Language()` 入口。
**修复**：
- 给玩家可见的语言按钮：跑 `langbtn --apply`（写死/缺目标项）或确认按钮 action 是 `Language("schinese")`。
- 首次启动默认中文：用 `config.default_language = "schinese"` 或 `lang` 子命令（`switch_default_language.py`，注意 `lang` 需先跑过 `i18n` 初始化）。**不要用 `define config.language = "schinese"` 硬锁**（玩家切语言会失效，见 [renpy_gotchas.md](renpy_gotchas.md)）。
- 修复顺序整体走 SKILL.md「中文显示不出来」：`langbtn --apply` → `lang` → `fonts` → `i18n`，别跳步重造。

### 1.2 翻译文件结构不对

**现象**：语言对了仍不显示。
**原因**：Ren'Py 只搜 `game/tl/<语言代码>/`（正确：`game/tl/schinese/script.rpy`；错误：`game/script_tl.rpy`、`tl_chinese/`）。文件内须是 `translate schinese ...:` 块。
**修复**：移到 `game/tl/<语言代码>/` 下；语言代码要与 `Language("...")` 参数一致。

### 1.3 `_` 函数被遮蔽（translation_shadow）⭐ 高危

**现象**：所有 `_()` 包裹的文本显示原文（无报错），或直接 `TypeError: 'int' object is not callable` 崩溃。
**原因**：脚本把内置翻译函数 `_` 重新赋值了，最典型是 **`$ for _ in range(10):`** 或 `init python: _ = ...`。
**发现**：`crash` 子命令（`builtin_shadow` / `translation_shadow` 规则）。
**修复**：循环变量改名（`for i in range(10):`），所有给 `_` 赋值的地方改名。`_` 被赋成非函数值时任何调 `_()` 的地方都可能崩，优先排查。

---

## 2. 部分文本翻译了但没显示

### 2.1 漏写 `!t` 标记

**现象**：名字框或 `[name]` 插值显示原文，但 strings 里明明有翻译。
**原因**：`[变量名]` 插值结果**默认不再翻译**，需 `[变量名!t]` 让插值结果再走一次翻译。
**发现**：`missing` 子命令；运行期表现仍需抽查。
**修复**：需要翻译的插值写 `text "[hero_name!t]"`。注意 `Character("Hina")` 字面量名字走 strings 捕获，而 `[变量]` 插值名字要 `!t`。

### 2.2 翻译块中的 `old` 字符串有大小写或标点差异

**现象**：有 `old "Hello"` 但原文是 `"hello."`，不匹配。
**原因**：`old` 与源串**精确逐字符匹配**（大小写、首尾空格、标点、换行都敏感）。
**修复**：别手写 `old`——用引擎 `translate` 生成模板或从源码精确提取；重复/冲突 `old` 用 `duplicate` 子命令查。另外同一字符串在多个文件写了不同译名的重复 `old` 也是常见不生效原因。

### 2.3 `Character("name")` 和 `translate strings` 不匹配

**现象**：名字框部分场景是中文部分还是英文。
**原因**：`Character("Hina")` 字面量进 `translate strings`；`Character(h_name)`（变量）或函数返回值不走 strings 静态捕获。
**修复**：变量名在定义处包 `__()`：`define h_name = __("Hina")` + `define h = Character(h_name)`，或用 `namebox` / `charname` 子命令审计。

### 2.4 `screen` 纯文本已自动捕获，别重复包 `_()`

**现象**：screen 里 `textbutton _("Play")` 显示异常或工具报提示。
**原因**：screen 里 `text "Play"` / `textbutton "Play"` 这类**纯字面量**本身就会被 Ren'Py 自动捕获进字符串翻译；多包一层 `_()` 属画蛇添足（`missing` 子命令对纯字面量报 INFO 提示）。注意区分：**含插值/变量的字符串**（`"Day [totaldays]"`）或动态表达式仍需按 §6/工作流 §5b.1 处理，并配 strings 条目。
**修复**：纯字面量去掉多余 `_()`，直接写 `textbutton "Play":` 并确保 strings 里有该 `old`。

### 2.5 升到 8.6 后声音块的译文失效（翻译 ID 变了）

**现象**：升级 8.6 或用 8.6 SDK 重跑 `translate` 后部分片段变原文；lint 报 `Orphan Translations`（id 形如 `start_d41d8cd9` 空摘要）。普通「voice + 台词」不受影响，中招的是**只有 voice / voice sustain 等非 Say 语句**的块。
**原因**：翻译 ID 是块源码摘要。8.5 及更早只计 Say，voice-only 块摘要恒为空（`d41d8cd9`）；8.6 把 voice 行计入摘要，id 变了，旧 tl 块成孤儿。
**发现**：`tlcheck <项目> --stale` 或 SDK lint 的 Orphan Translations。
**修复（按优先级）**：
1. 用**游戏自带引擎**（或同版本 SDK）重跑 `translate <lang>` 对齐 id。
2. 已有旧译文：把旧块 `new` 搬到新骨架对应块（内容没变只是 id 变，别整批重译）。
3. `config.tlid_only_considers_say = False` 只能救含 Say 的块，救不了 voice-only 的空摘要差异。

---

## 3. 运行时崩溃

### 3.1 `int()`/`float()` 转换 None

`TypeError: int() argument must be ... not NoneType`——存档变量或新加变量未初始化。用 `int(x or 0)` 或先判 `is not None`。`crash` / `type` 子命令可查常见 `unsafe_intconv` 点。

### 3.2 `map()` 等迭代器一次性消费

7.x（Py2）正常、8.x（Py3）报错或结果为空：`map`/`filter`/`zip` 在 Py3 返回迭代器，消费一次即空。要复用或多次遍历时包成 `list(map(...))`。`crash` 的 `map_misuse` 可查。

### 3.3 `_()` 遮蔽后任意处崩溃

同 §1.3：`_` 被覆盖为非函数值时任何翻译调用点都会炸。跑 `crash` 定位赋值点，改掉 `_` 变量名。

---

## 4. 翻译后 UI 错乱

### 4.1 `{tag}` 在翻译中被破坏

`{b}`、`{color=...}` 等标签被删、改或括号错位。用 `integrity` 子命令（或 `tlcheck`）检查标签配对；结构性标签损坏走 `tlcheck --fix --settle`（按原文还原结构），低置信条目按报告逐条人工判。

### 4.2 `\n` 换行符不一致

`old` 与 `new` 的 `\n` 数量大幅差异导致间距/布局错位。`integrity` / `fmtlint` 检查；确需调整排版时同步检查文本框高度。

### 4.3 `[[` 转义字符被破坏

原文 `"Press [[ESC] to continue"` 被改成 `"按 [ESC] 继续"` → 引擎把 `[ESC]` 当变量插值，显示空白或报未定义。`[[` 必须保留（同理 `{` 字面量写 `{{`，`%` 写 `%%`）。`integrity` 可查。

### 4.4 翻译后字符串超长/超短

按钮/标题/固定框撑破或大片空白。`fmtlint` 的 length-ratio（E011 类比值粗筛）可查极端比例；**是否顶破按渲染宽度算**（全角 1.0 em、拉丁 0.5 em）。英→中通常只在固定尺寸控件出问题；英→德/法/俄膨胀预算见 [translation_workflow.md](translation_workflow.md) §8b。修复调文案长度、加合理 `\n` 或改 gui 尺寸，别硬塞。

---

## 5. 角色/名字问题

### 5.1 Character name 翻译不生效

| 原因 | 特征 | 处理 |
|------|------|------|
| `who_prefix` / `who_suffix`（或 `what_*`）前后缀 | 名字框实际显示 `[Hina]`，strings 匹配完整串 | `old` 必须含前后缀（`namebox` / `sync_namebox_translation.py` 可检测） |
| name 是变量 | 不走 `translate strings` | 变量定义处包 `__()`（§2.3） |
| `old` 字符差异 / 重复 | 多空格、大小写差异，或多文件重复 `old` | 重新精确提取，`duplicate` 查重 |
| 名字框其实是自定义 screen 的 `text` | 走 screen 字符串捕获 | 统一放 `translate strings` |

优先跑 `charname` 或 `namebox`（子命令）审计，细节另见 [namebox_translation.md](namebox_translation.md)（`old` 重复是致命错误不是覆盖）。

### 5.2 角色名 v.s. 纯叙述中称呼不一致

名字框走 `strings`，正文叙述里的称呼走 say 块翻译——两者是不同条目。用 `termlock` / `names/unify_name_translations.py` 对齐，并把标准名写进术语表。

### 5.3 名字前后缀与隐藏包装

除 `who_prefix/suffix` 外，有些补丁或 script 会对 `who` 做二次拼接；`old` 必须等于引擎最终送入翻译的完整文本。在源码搜角色定义参数并用 `charname` 核对实际 old。

---

## 6. 漏翻

### 6.1 Python 块中的文本被忽略

`init python:` / `$` 块里的字符串字面量不被自动提取器捕获。修法：用 `_()`（或运行时翻译 `__()` 注意初始化时机，`init` 阶段语言未设定别用 `_()` 求值——见 [translation_workflow.md](translation_workflow.md) §5b.1）包裹，或改用 label 下正常对话语法；硬编码 `renpy.say` 可用 `patchsay` 子命令（`patch_renpy_say.py`）批量改。动态拼接字符串用全大写占位符方案（见 [renpy_gotchas.md](renpy_gotchas.md)）。

### 6.2 `renpy.input()`/`renpy.notify()` 中的文本

参数不被自动捕获：`renpy.notify(_("Achievement unlocked!"))`。用 `missing` 子命令检测。`_()` 必须在运行期调用而非 `init python` 里预存。

### 6.3 screen 中属性值文本

`textbutton "Play"` 标签会自动捕获；`tooltip`、字典属性值、非纯文本参数不一定自动捕获。用 `missing` 子命令（UI 缺 `_()` / 按钮未捕获 / 函数调用 / 翻译标志一并查）排查。注意与 §2.4 区分：纯 `text`/`textbutton` 字面量本身进 strings，别重复包 `_()` 又忘了 strings 条目。

### 6.4 对话框边角料文本

"Save/Load/Preferences/Skip/Auto"、"Are you sure..."、"Page X of Y" 等常在 `game/screens.rpy`、`options.rpy`、`gui.rpy`，只翻剧情脚本时容易漏。对这些 GUI 文件跑 `strings` 提取，或补 `translate strings`；引擎自带模板可参考但注意版本差异。

### 6.5 NVL 模式翻页提示

NVL 内置翻页提示字符串走引擎内部定义，必要时在 `translate <lang> strings:` 里手动补对应 `old`/`new`（以游戏实际出现的提示原文为准核对，不要盲猜 `old`）。

### 6.6 整个文件没有译文——检查器却报全绿

**原因**：`untranslated` 只扫 tl 目录内部；机翻管线只导出一部分文件时，没生成 tl 的源文件在视野外（如 124 个源脚本只有 70 个 tl 文件）。
**发现**：`tlcoverage <项目> -l schinese`（按 tl 文件镜像约定求差集；注意区分「仅素材引用」文件，不拿总数硬算缺口）。
**修复**：用游戏自带引擎（或同版本 SDK）生成缺失骨架再翻译；骨架不含运行时构造文本，仍需按 [translation_workflow.md](translation_workflow.md) §5b 目验。

### 6.7 改了原文之后，那几句又变回英文

**原因**：translate 块名含原文摘要 hash；原文改动后旧块成孤儿，新骨架若没重新生成，检查器看不到新块。
**发现**：`tlcheck <项目> --stale`（比对块内原句在 `game/` 源码里是否还存在，短句 <10 字符不判降噪；属可选维度不入 `all`）。
**修复**：重跑 `translate <lang>` 出新骨架，把旧块仍适用的译文迁过去再重译变动句。判定细则见 [tl_check.md](tl_check.md)。

---

## 7. 译名不统一

### 7.1 同一人名在不同文件中有不同翻译

多人/多批翻译无统一术语表，或同一角色在不同语言块重复写了不一致的 `old`。建 `glossary.json` 后用 `termlock` 查漂移，改译名走 `names/apply_glossary_body.py` 产出 apply 批次 JSON（统一经 `autotranslate apply` 落盘）；中文↔中文分歧走 `unify_name_translations.py --step zh-discover` → AI 裁决 → `--step zh-apply`（见 [translation_workflow.md](translation_workflow.md) §2.6）。

### 7.2 角色名变体未被识别

`Hina` / `hina` / `Hina-chan` 等是完全不同的字符串，各自需要独立翻译条目。把所有正式写法登进术语表（`src` 大小写敏感仅在有真实碰撞时开启），正文残留英文/错名用 `termlock` 查、`apply_glossary_body.py` 批量统一。

---

## 8. 分析/生成工具相关

### 8.1 重新生成翻译模板后已有译文丢失/不匹配

**原因**：引擎 `translate`（`generate_translations`）只扫可提取文本，且**会按模板重写/新建文件**；若用错引擎版本还会让翻译 ID 摘要变化（§2.5）。
**预防**：跑生成前**先备份 `game/tl/`**；用游戏自带引擎生成；生成后用 merge 方式合并新旧译文（不要直接清空覆盖）。缺文本时用 `_()` 在运行期补捕获，而非手抄 `old`。

### 8.2 `config.developer = True` 下的黄色下划线

开发者模式下「已有翻译」文本显示黄色下划线，是开发辅助标记**不是报错**；关掉 `config.developer` 或发布版即无。有下划线 = 翻译已匹配生效；无下划线且显示英文 = 未匹配。

### 8.3 `TranslateString` 与 `TranslateBlock` 的区别

| 类型 | 语法形态 | 用途 |
|------|----------|------|
| `TranslateString` | `translate schinese strings:`（块内 `old`/`new`） | 字符串字面量：人名、按钮、notify 文本等 |
| `TranslateBlock` | `translate schinese <label>_<hash>:` | 整段对话/菜单块（按 ID/摘要挂载） |

用 `strings` 写一整段对白替换不会按对话块生效；反过来把独立 UI 词写进 say 块也查不到。补 GUI 词进 `strings`，改对白进对应 `<id>` 块（或让引擎生成骨架）。

---

## 9. 跨平台与字体问题

### 9.1 浮点数临界判断不稳

跨平台/不同渲染帧率下临界比较（如 `if score == 10.0:` 或紧贴阈值的 `>= 10.0`）容易因累计误差抖动。阈值判定加容差 `abs(score - 10.0) < 1e-6`（或 `>= 10.0 - 1e-6`），计数类逻辑直接用整数表示（如按「分」存 1000 代表 10.00）。无法在 PC 静态检出，需在目标平台实跑。

### 9.2 字体文件缺失 / 没接中文字体（整篇方块）

整篇中文方块 = 字体缺文件、路径写错或默认字体不含中文。放字体到 `game/fonts/`，设 `gui.text_font` 等（或跑 `fonts` 子命令），并跑 `fontcheck` 验证文件存在（含 rpa 内引用）与字体替换映射。映射三元组写法与静默回退陷阱见 [advanced_tools.md](advanced_tools.md) 与 [renpy_gotchas.md](renpy_gotchas.md)。

### 9.3 字体缺字（字形级，译文正确但显示方框/XX）⭐ 易误判

> 本节只讲**字体 cmap 漏字形**；另一类是源文件本身含 U+FFFD 替换符（编码数据损坏），可用编辑器全局搜索 `\uFFFD` 定位损坏行并从备份恢复，跟字体缺字是两回事。

**现象**：绝大多数中文正常，只有个别次常用字显示 `□/XX`（如「你**踉跄**着」显示「你XX着」）。
**原因**：用的中文字体是精简子集（如 `SourceHanSansLite.ttf`），漏收部分字。区别于 §9.2 的整篇方块，也区别于 U+FFFD 的译文数据损坏。

**发现（别靠肉眼截图）**：
```powershell
python scripts/renpy-tools-cli.py fontcheck <项目> -l schinese
```
`fontcheck` 第 3 节把译文里**实际出现的全部汉字**与生效字体 cmap 求差集，报缺字、码点、次数。字形级检查依赖 fontTools（`pip install fonttools`），没装只跳过该节、不影响其余字体检查。

**修复（按推荐度三选一）**：
1. **补字形到现有字体（推荐，不改观感）**：用 `scripts/translate/patch_glyphs.py` 从全字库 donor 移植缺字轮廓：
   ```powershell
   python scripts/translate/patch_glyphs.py <项目> -l schinese          # 试运行看缺字与 donor
   python scripts/translate/patch_glyphs.py <项目> -l schinese --apply   # 写回（自动 .bak、原子替换）
   ```
   写后清 `game/cache/` 再重启游戏验证；回滚还原字体 `.bak`。细节见脚本头注。
2. **换全字库字体**：改指 Noto Sans SC 完整版等——覆盖全但**改变整体字形风格**，可能引起行宽/断行联动。
3. **改译文用同义常用字**：零字体改动但损失原作用词，只适合缺字极少且语义无损的情况。

判据速记：缺字几十以内且分散 → 方案 1；成百上千 → 字体本身是子集，方案 2；规模一律以 `fontcheck` 全扫数字为准。

### 9.4 文件编码

`.rpy` 与脚本文件统一 **UTF-8 无 BOM**；Windows 编辑器存成 GBK 或带 BOM 会导致乱码或解析报错。`fmtlint` / `lint` 可先跑，写文件用明确 UTF-8 编码的工具（不依赖编辑器默认编码）。

---

## 10. 疑难杂症排查流程

某段文字不显示中文时按这条链走（每步过了再往下）：

1. **看有没有 `game/tl/`**：没有 `tl/` 却有中文 → 走 `payloadscan` 查第三方 `config.replace_text` 载荷（见 [replace_text_hook.md](replace_text_hook.md)），不走下面 tl 链。
2. **看目录与文件**：文件在 `game/tl/<当前语言>/` 下吗？块头是 `translate <当前语言> ...` 吗？当前游戏语言真是该语言码吗（`langcheck`）？
3. **看文本走哪条翻译路径**：
   - 对话/选项（TranslateBlock）→ 找对应 `translate <lang> <id>:` 块在不在、是否成了孤儿（`tlcheck --stale`）→ 没有则 `tlcoverage` + 生成骨架。
   - 名字/UI 字符串（TranslateString）→ `strings` 里有没有 `old`，`old` 是否与最终文本逐字一致（含大小写、标点、前后缀、无重复）→ `duplicate` / `charname` / `missing` 辅助查。
   - Python 动态文本 / `notify` / `input` → 运行期有没有 `_()`（别在 `init python` 里提前 `_()`）→ `_` 有没有被 `for _ in` 遮蔽（`crash`）→ 变量插值 `[name]` 是否需 `[name!t]`（`missing`）。
4. **看是否命中已知机制**：纯 `text "Play"` 字面量看 strings 条目而非重复 `_()`；`developer = True` 下看有没有黄色下划线判断翻译是否已生效；有译文仍方块按 §9.2 / §9.3 分流。
5. 上面都过完仍复现 → 进游戏实跑最小复现路径，别只靠静态脚本连跑。

---

## 附录：工具速查（统一走 `scripts/renpy-tools-cli.py`）

在 skill 根目录跑；子命令完整参数用 `--help` 查，全量清单跑 `python scripts/renpy-tools-cli.py list`。

| 问题 | 子命令（`python scripts/renpy-tools-cli.py <子命令> <项目>`） |
|------|------|
| 崩溃风险 / `_` 遮蔽 / 类型隐患 | `crash` / `type` |
| UI 文本缺 `_()` / 按钮未捕获 / 函数文本 / 翻译标志误用 | `missing` |
| 名字交叉核对 | `auto` |
| 角色名完整性 / 名字框同步 | `charname` / `namebox` |
| 标签与变量结构完整性 / 格式 lint | `integrity` / `fmtlint` |
| 重复 `old` / 未翻译空译 | `duplicate` / `untranslated` |
| 整文件覆盖缺口 / 孤儿块 / 三级质检 | `tlcoverage` / `tlcheck --stale` / `tlcheck` |
| 术语漂移 / 漏翻 | `termlock` |
| 字体接入与字形缺字 | `fontcheck`（补字用 `scripts/translate/patch_glyphs.py`） |
| 语言链路 / 按钮修复 / 默认语言 | `langcheck` / `langbtn` / `lang` |
| SDK lint 与翻译专项（需 SDK） | `lint` |
| 打包体检一把跑 | `all` |

直接跑脚本的（非 CLI 顶层子命令，路径相对 `scripts/`）：人名统一 `names/unify_name_translations.py`、按术语表回填 `translate/autotranslate.py`、补字形 `translate/patch_glyphs.py`。
