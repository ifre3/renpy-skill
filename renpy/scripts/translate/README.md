# translate/ — AI 翻译写入与修补

> 本组是「翻译写入与修补小工具」；统一 CLI、全局安全网与回填 JSON 契约见 [../README.md](../README.md)，全量清单见 [../INDEX.md](../INDEX.md)。

本组只留**会改文件**的工具：回填、修补、名字框同步。只读检查器已全部归位 `../checks/`。
润色是本组下游：`../polish/` 的产出最终经本组 `autotranslate.py apply` 回填。

| 脚本 | 功能 |
|------|------|
| `autotranslate.py` | **补译/补漏与小批量机翻工具**（非专业整游初翻管线；整游初翻优先让用户用 AiNiee/LinguaGacha 等外部工具）：扫描 → 分批 LLM 翻译 → 校验 → 安全回填，也支持宿主 AI `scan --skip-same` 后生成 JSON `apply --input` 回填。官方 `translate` 骨架预填原文，扫描/补译须加 `--skip-same`，`apply --input` 回填预填骨架须加 `--overwrite` |
| `sync_namebox_translation.py` | 角色名字框同步：按术语表生成 `translate strings` 条目。三类说话人写法（`Character()` / 带标签裸 define / 内联），带 `{color=}` 的名字**整串匹配且译文保留标签**；`--stub <路径>` 写独立文件（默认试运行，`--apply` 才写） |
| `fix_translation_comments.py` | 翻译注释中的术语反向恢复 |
| `patch_renpy_say.py` | 修补 Python `renpy.say()` 硬编码英文 |
| `patch_glyphs.py` | 给字体补齐译文缺字（子集字体漏次常用字→方框/XX）：定位生效字体→cmap 差集→从 donor 移植字形；默认试运行，`--apply` 写回并自动 `.bak`，`-o` 另存。需 `fontTools`。判据见 `references/translation_troubleshooting.md` 9.3 |
| `fix_missing_tags.py` | 高置信修补 HTML/size/w/i/s 丢失标签；默认 dry-run，人工清单默认写 `<游戏根>/.cache/fixtags_manual.json`；项目专属行号覆盖表只经 `--overrides` 外部 JSON 传入（代码默认空表，跨平台正斜杠键）。结构性标签损坏优先 `tlcheck --fix --settle` |
| `image_text.py` | 图片烧录文字处理（`translate` 块碰不到的像素字）：`scan` 解包 rpa + 多进程检测候选 → AI 看联系表判定 → `scaffold` 出译文骨架 → `apply` 擦字叠中文写入 tl 目录（默认只读盘点；替换需用户明确授权，`--apply` 落盘 + `.bak`）；`gui` 给人兜底。判据/工作流/授权门/工具边界见 `references/image_text_translation.md` |

详见 [../README.md](../README.md)（回填安全规则、JSON 格式与 `.bak` 契约）；`autotranslate.py` 机翻主线的完整用法与参数档位见 [../../references/translation_workflow.md](../../references/translation_workflow.md) §3.1。
