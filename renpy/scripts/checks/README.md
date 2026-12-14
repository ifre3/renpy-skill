# checks/ — 只读检查器

> **要点已内联到 [../README.md](../README.md)「checks/ — 只读检查器」一节**，本文件只留本组边界摘要。

全部**只读审计**，只报告问题不改文件；唯一例外是用户显式点名的导出：`check_untranslated --csv`、`check_charname_translation --stub`。
会写文件的工具（AI 回填、修补、名框同步）在 `../translate/`。想"找出问题"来本组（或 `renpy-tools-cli.py all`），想"修掉问题"去 `translate/`。

每个检查器声明模块级 `CHECKER`（`name`/`summary`/`takes`/`requires_tl`），门面的子命令由此派生这四项；「子命令名→脚本路径」映射仍是手写的 `TOOL_SCRIPTS`。

详见 [../README.md](../README.md)（检查器契约、`check_label_issues` 误报边界、名字框机制、lint_rpy 定位）。

名字栏（`check_charname_translation`）另有专门文档：[../../references/namebox_translation.md](../../references/namebox_translation.md)
——讲清「三类说话人写法」与「`tl` 查找是**全串精确匹配**，带 `{color=}` 标签时 `old` 也必须带标签」，
这两个坑都会让只认 `Character("Name")` 的工具扫出 0 个名字并误报全绿。

## 实验性检查器（不入门面）

**`check_scene_term_drift.py`** — 同一场景里「同一个词译成两种样子」的检测。

```bash
python checks/check_scene_term_drift.py <项目> [--lang schinese] [--split] [--json]
```

管的是术语锁（`check_term_lock`）够不着的**普通名词**：专名有锁可查，而「颗粒饲料 /
颗粒」「ice cream 有时冰淇淋、有时冰淇」这类同一场戏内的长短不一，只能整场读完才发现。
判据全靠统计推断、不做词典：同 label 内该英文词出现 ≥3 句、全项目 ≥4 句；候选译法 =
出现句译文里支持率 ≥40%、专指度 ≥70%、首尾不是虚词/量词的 2~4 字片段；只有「长短两版
都在用，短的是长的真子串，多出来那截不是虚词，且短版在句里前后都是词边界」才报
DRIFT。AfterDark 0.26 实测：16k 行里 3 条 DRIFT，其中真正的问题是 `pellets` → 三处
「颗粒饲料」、两处「颗粒」。

**它是实验性的**：语义正确性靠统计猜，误报类型已知三种——① 被截断的台词（`last nig-`
译作「新纹——」）算短译；② 同一个词在不同复合词里（`school supplies` / `art supplies`
→ 学校用品 / 美术用品）；③ 方位/量词后缀（`水洼旁` / `水洼`）。所以退出码 1 只代表
「有值得人眼看一眼的条目」，不能当自动验收；`--split`（两种译法都在用）噪声更大，
默认关闭。批量审稿里建议只作「抽检线索」，别写进硬闸。
