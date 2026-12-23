# 图片烧录文字汉化（baked-in text）

> Ren'Py 的 `translate` 块只处理**字符串**（对话/菜单）。有一类文字是**画进图片像素里**的——
> 过场字幕、标题画面、菜单按钮、HUD 标签、地点标牌——引擎眼里它就是一堆像素，没有任何
> 字符串可提取，翻译系统永远碰不到。本页是这类文字的判定、工具链与工作流的**唯一完整出处**。
> 工具：`scripts/translate/image_text.py`（scan / scaffold / apply / gui）。

## 〇、授权门（硬性：图片替换默认不做）

图片替换是**资产级改动**：按帧改图、成批写进 `tl/<lang>/images/`，风格与体量都要人拍板。
所以本页不是汉化默认流程的一步，默认只允许**只读盘点**：

| 动作 | 默认 | 条件 |
|------|------|------|
| `scan` 解包检测、看联系表、统计候选 | ✅ 可做 | 无 |
| 汇报「多少帧 / 哪些场景 / 涉及哪些界面」 | ✅ 必做 | 盘点后先报，再问 |
| `scaffold` 填译文、`apply --apply` 写图 | ❌ 默认禁止 | 用户明确同意，且范围（全部 / 指定场景 / 指定帧）说清 |

- 用户没提图片字，就只在交付里列为待办，不自行开工；不得以「更完整」为由扩大范围。
- 一次授权只覆盖当批清单；新增帧、换场景、改风格都要重新确认。
- 文本层（`tl/*.rpy`）全绿即可交付；图片字是独立可选项，不是汉化完成的默认标准。
- 授权记进工作目录 `approval.md`（谁、何时、范围），后续批次据此续跑。

## 一、判定：什么时候需要走这条路

| 现象 | 归因 | 走哪条 |
|------|------|--------|
| 对话/菜单有英文，但 `tl/<lang>/` 里能搜到对应原文 | 普通未翻译字符串 | 正常 `translate` 流程 → `translation_workflow.md` |
| 一段过场/标题的字怎么搜脚本都搜不到，`tl` 里也没有 | 字烧录在图片像素里 | **本页** |
| 显示中文但 `game/tl/` 不存在 | 第三方 `config.replace_text` 机翻 | `replace_text_hook.md`（不是本页） |
| 只有个别字/名字没翻 | 字体缺字形 / 名字栏没同步 | `translation_troubleshooting.md` / `namebox_translation.md` |

**快速证伪**：在 `game/tl/<lang>/` 和源 `.rpy` 里 grep 那段文字的英文原文。搜不到、且该画面是
图片序列（文件名带编号如 `4scene (24).webp`）或标题图 → 烧录文字，走本页。

## 二、原理与硬性边界

- Ren'Py 翻译目录图片覆盖机制：语言为 `schinese` 时，`game/tl/schinese/<与 game/ 下完全相同的相对路径>`
  的图片会**优先于**原图（含 `archive.rpa` 内）被加载。例：`game/gui/main_menu.png` →
  `game/tl/schinese/gui/main_menu.png`；`game/images/ui/title.png` → `game/tl/schinese/images/ui/title.png`。
  **路径不镜像会静默回退原图**（看起来像"跑了但没生效"）。所以汉化 = 生成同名中文图按原路径写进
  tl 目录，**不改原文件、不用重打包**；`image_text.py` 已按此规则自动镜像，不需要手写子目录。
- 因此唯一可行路径是**替换图片**：读出原图 → 擦掉原文字像素 → 在原位置叠中文 → 按原名写回 tl 目录。
- 确定性的重活（解包/检测/擦字/排版/写盘/备份）交给脚本；**判断**（哪些帧真有字、译什么、背景类型）
  交给 AI 看候选表定。GUI 确认页只是给人兜底的可选层，AI 不需要走。
- 运行中的游戏实例不会热加载图片，改完必须**重启游戏**才生效。

## 三、AI 直接用脚本的工作流（四步）

假设游戏在 `<GAME>`，过程目录默认 `<GAME>/.cache/<日期>_image_text/`（对齐根约定 #6，不进 `game/`）。

### 0. 前置
```
python image_text.py scan <GAME>              # 扫 game/ 散图 + 全部 *.rpa，多进程检测带文字的帧
```
- 扫描面：`game/` 下散图（跳过 `tl/`、`cache/`、`saves/`）+ `game/*.rpa` 全部条目，同名散图优先；写盘按原相对路径镜像到 `tl/<lang>/`。
- 大项目可用 `--pattern` 收窄（正则，匹配相对路径），如 `--pattern "gui/|4scene"`；不加则全扫。
- 解包走 RPA 头 `RPA-<ver>\n<offset hex> <key hex>`，索引 zlib 压缩，条目偏移/长度要 `^key`。
- 检测判据（已用真/假样本校准，见下）：`bg<15 and 0.0012<bright<0.09 and bw>0.05`。
- 产出：`candidates.json` + `contact_*.jpg`（候选联系表）+ `originals/`（候选原图）。
- `bg`（整图平均亮度）是最强区分特征：**烧录文字卡背景极暗（bg<10），角色立绘/场景 bg>27**。

### 1. AI 判定候选（关键，脚本不替人下结论）
看 `contact_*.jpg` 逐格判定：
- **真文字卡**：纯黑/暗背景 + 集中白色文字行 → 保留。
- **误检**：立绘、场景、特效（白发角色、亮色画面常被误判）→ 剔除。
把判定结果记下来，下一步只针对真文字卡。

### 2. 生成译文骨架并填写
```
python image_text.py scaffold <GAME>          # 生成 translations.json（每帧 text/box/size/bgtype/use）
```
AI 编辑 `translations.json`：
- `text`：译文（`\n` 换行）；`use: true` 表示要处理。
- `box`：文字框像素坐标 `[x0,y0,x1,y1]`，scan 已自动定位，必要时按原图微调。
- `size`：字号，按框高自适应给出（约框高×0.45）。
- `bgtype`：`black`（纯黑底，涂黑）/ `soft`（暗背景，上下像素插值填充，避免色块）/ `none`（不清字，仅叠字）。
- 译 Latin/宗教引用等要按语境（如 `ISAIAH 49:15-16` = 以赛亚书 49:15-16，不是字面音译）。

### 3. 试运行 → 落盘
```
python image_text.py apply <GAME>             # 默认试运行：只列清单，不写盘
python image_text.py apply <GAME> --apply     # 真正写入 tl/<lang>/images/
```
- 写入安全（对齐根约定 #7）：默认试运行；`--apply` 才落盘；首次写入自动 `.bak`（fail-closed，
  备份失败即停）+ 原子替换（`os.replace`）。
- **前置**：`--apply` 前必须已过 §〇 授权门（用户明确同意且范围写进 `approval.md`）；未授权只跑
  试运行、把清单和体量报给用户，不落盘。
- `-l <lang>` 指定目标语言，默认 `schinese`。
- 落盘后重启游戏验证。

### 4. （可选）给用户手动兜底
```
python image_text.py gui <GAME>              # 启动本地静态服务并打开可视化确认页
```
页面资源随 skill 分发在 `assets/image_text_editor/`，数据无关：在页面里选工作目录的
`candidates.json` 和 `originals/`，逐张勾选/改译文/拖框，导出 `translations.json` 放回工作目录，
再 `apply --apply`。AI 路径不需要 GUI；只有在 AI 判定拿不准、想让人逐张确认时才用。

## 四、擦字三种模式怎么选

| bgtype | 适用 | 做法 |
|--------|------|------|
| `black` | 纯黑底白字（多数 glitch/标题卡） | 文字框涂黑，叠中文 |
| `soft` | 暗房间/暗场景旁白（如 scareroom） | 取框上方像素做垂直梯度填充，模拟暗背景，避免矩形色块 |
| `none` | 字在复杂画面上、清了会破坏画面 | 不清原字，仅叠中文（会中英并存，仅兜底） |

复杂帧（乱码与字交织、字压在人物上）单独处理：可把整个中央区涂黑成干净黑带再叠字，牺牲装饰保可读。

## 五、工具边界（何时不用本工具）

| 工具 | 能做什么 | 边界 |
|------|----------|------|
| 本工具 `image_text.py` | 批量检测+定位+擦字+叠中文，本地、免费、可批量；扫 rpa+散图，写盘按原相对路径镜像 | 检测是启发式，需 AI 看表剔除误检；擦字质量依赖背景干净度；不处理视频 |
| **RuneTranslate**（runetranslate.com，Win/Mac/Linux） | 专为烧录文字：detect→clean(重建真实背景)→typeset→bake；支持 Ren'Py `.rpa` 免重打包；文字框可拖/缩放/旋转/撤销 | 检测/清洁走托管服务有每日限额（免费档只能看不能改图）；明确**不支持批量**；翻译走自己的 API。适合复杂帧逐张精修 |
| manga-image-translator / BallonsTranslator | 漫画气泡：自动检测→擦除修复→嵌字，开源可本地 | 偏漫画排版，游戏画面需适配 |
| LunaTranslator / RenpyLens | Hook/OCR **实时覆盖**字幕，不改游戏文件 | 即时看懂剧情用，不生成永久汉化 |

**组合建议**：先用本工具批量出图，个别复杂帧（乱码/暗房间/字压人物）再用 RuneTranslate 逐张精修背景。

## 六、字体

优先用游戏自带 `game/Fonts/` 里的中文字体（源文件非 ASCII 名也能用）。工具自动挑 `SourceHan`/`Noto`/
`wqy`/`simhei`/`msyh` 等；找不到时 PIL 用默认字体，**可能缺中文字形导致方块**，此时要显式指定字体
（对齐 `typography.md` / `advanced_tools.md` 的字体注入法）。

## 七、入库约定提醒（维护者）

新增脚本只需两步，不存在「五处登记」：

- 检查器 → 模块顶层声明 `CHECKER`（`name`/`summary`/`takes`/`requires_tl`），门面自动派生；
  需上 CLI 的写入类工具 → 在 `shared/tool_registry.py` 加一行路径；
- `python scripts/renpy-tools-cli.py docs --write` 重生成 `scripts/INDEX.md`，
  然后 `cd scripts/tests && python -m unittest discover` + `python package.py --check`。

SKILL.md 场景路由表按「类别 + 场景」归并维护（不是新增一个脚本就加一行）；单工具参数与判据写在本文件，reference 索引挂 `references/README.md`。
