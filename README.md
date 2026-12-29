# renpy-skill

[![version](https://img.shields.io/github/v/tag/ifre3/renpy-skill?label=version)](https://github.com/ifre3/renpy-skill/releases)
[![skills.sh](https://img.shields.io/badge/skills.sh-renpy-blue)](https://skills.sh/ifre3/renpy-skill/renpy)

A Ren'Py workbench for AI agents: localization, QA, builds, unpacking, walkthroughs — one entry point.
给 AI Agent 用的 Ren'Py 视觉小说工作台：汉化、质检、打包、解包、攻略，一个入口走完。

[English](#english) · [中文](#中文)

## English

Most of the work on a Ren'Py project isn't hard, it's fiddly. Over the course of a single localization you'll trip over mismatched quote counts in tl files, translations that break the moment a variable sneaks in, missing glyphs that render as tofu, character names that never got translated, and the same character called two different things in chapter 3 and chapter 7. Then there's the build that ships as nothing but rpa and rpyc. The community has answers to all of it — they're just scattered across old forum threads and half-remembered bug reports, and they contradict each other.

This repository collects them behind one entry point, so the agent can work out which path applies, and knows when to stop and ask.

The promise is routing, not reinvention. Built-in tools are kept to small, focused scripts for jobs that really need them; everything else is referenced or integrated — Ren'Py's own SDK and interpreter, decompilers, translation tools, MCP servers already connected in the host. If a tool is installed, call it directly; if a thin bridge is unavoidable, keep it thin; never copy, fork, bundle or silently download third-party code. Keeping the toolset deliberately small is part of the design: one entry point should stay cheap to maintain.

### Install (30 seconds)

```bash
npx skills add ifre3/renpy-skill
```

Or copy the skill in by hand:

<details>
<summary><strong>Claude Code</strong></summary>

```bash
git clone https://github.com/ifre3/renpy-skill
cp -r renpy-skill/renpy ~/.claude/skills/renpy
```

</details>

<details>
<summary><strong>OpenClaw</strong></summary>

Same two steps, with `~/.openclaw/skills/` as the target.

</details>

<details>
<summary><strong>Codex, or any other agent</strong></summary>

Drop it into that client's skills directory. There are no dependencies; plain Python is enough.

</details>

Once it's in place, say "localize this game into Chinese" in the conversation and it will find its own way in.

### First run

Whatever you're about to do, have it run every check it can first. This step is read-only — nothing is written to your project.

```bash
python renpy/scripts/renpy-tools-cli.py all <game-dir> -l schinese
```

Anything it can't run, it tells you why and what to fix first. Exit code 1 means it found problems, not that it crashed. Add `--json` for machine-readable output.

### What it actually handles

This isn't "write me a couple of lines of rpy". These are the cases it genuinely branches on:

- **Localization is not one command.** With `game/tl/` present it takes the normal path. A build with no tl directory that's already in Chinese gets its payload scanned, and only the promo injections stripped — `config.replace_text` stays intact, because deleting it takes the whole translation with it. Builds that are rpa/rpyc only go through strings collection, which yields a template without unpacking anything.
- **Lint depends on the engine version.** 8.0 and up goes through the SDK. On 7.x the SDK's lint verdict isn't trustworthy, so it validates in place with the interpreter the game ships — and backs up `old-game/` before touching scripts, so existing saves survive.
- **QA doesn't say "looks fine".** tl files are graded crash / display / advisory; the term lock reports LEAK / DRIFT / MIXED; coverage comparison catches the gaps that "everything translated" quietly misses.
- **Polishing doesn't re-polish.** One pass per batch, a ledger so nothing gets redone, criteria re-read every two batches on long runs so the session doesn't drift, MQM sampling for the scores.
- **It finishes the job.** Windows, APK and Web builds; text baked into images is inventoried read-only first, and whether to swap it is your call.
- **Player side too.** Unpack, edit saves, unlock galleries — gallery state lives in `_seen_ever`, not `_seen_images`, which most tools get wrong — and generate a walkthrough.

### When to reach for it

- You have a visual novel and want to go from extracting text all the way to shipping a build
- Localization is finished, but the game won't switch to Chinese, or it switches and shows tofu, or the name box is still English
- One character, two spellings, and you're proofreading until your eyes blur
- All you have is rpa / rpyc, and you want a translation template without touching the original
- You want a gallery, stats or settings screen without tripping over layout and fonts
- You want to unpack someone else's game, edit saves, unlock content, or put together a walkthrough

### When it gets it wrong

If a tool misjudges, the docs don't match reality, or a command needs a detour, record it — the next person will see it:

```bash
python renpy/scripts/renpy-tools-cli.py feedback add --kind K --tool T --symptom S
```

### License

MIT

---

## 中文

Ren'Py 的麻烦不在于难，而在于碎。一个汉化项目跑下来要碰的东西太多了——tl 文件的引号奇偶、译文里混进变量导致一换语言就崩、字体缺字显示成方块、角色名忘了汉化、同一个人物在第三章叫露西第七章叫鲁茜、手上只有 rpa 却没有源码。这些社区里都有答案，只是散在老帖子和别人的踩坑记录里，还经常互相矛盾。

这个仓库把它们收在一起：让 AI 自己判断该走哪条路，也知道什么时候该停下来问你。

一站式不等于全都自己写。内置工具只保留「非它不可」的精要脚本；其余能力靠引用和集成——Ren'Py 官方 SDK 与自带解释器、反编译工具、翻译工具、宿主已连接的 MCP。装了就直接调，确需桥接才写薄封装，不复制、不 fork、不捆绑、不静默下载第三方源码。工具面刻意保持克制：一站式是「统一路由」的承诺，不是把所有东西重造一遍的承诺，这样入口才能长期维护得起。

### 安装（30 秒）

```bash
npx skills add ifre3/renpy-skill
```

或者手动拷贝：

<details>
<summary><strong>Claude Code</strong></summary>

```bash
git clone https://github.com/ifre3/renpy-skill
cp -r renpy-skill/renpy ~/.claude/skills/renpy
```

</details>

<details>
<summary><strong>OpenClaw</strong></summary>

同样两步，目标目录换成 `~/.openclaw/skills/`。

</details>

<details>
<summary><strong>Codex 或其他 agent</strong></summary>

放进该客户端对应的 skills 目录即可。这个技能不吃依赖，纯 Python 就能跑。

</details>

装好之后，在对话里说一句「把这个游戏汉化成中文」，它会自己找入口。

### 先跑一次

不管接下来要做什么，先让它把能检查的都检查一遍。这一步只读，不会动你的项目：

```bash
python renpy/scripts/renpy-tools-cli.py all <游戏目录> -l schinese
```

跑不了的项会说明为什么跳过、接下来该补什么。查出问题时退出码是 1，代表「有问题」，不是「程序炸了」。需要机器可读的结果时加 `--json`。

### 它到底能做到什么程度

不是「帮你写两句 rpy」。下面这些是它真的会分情况处理的：

- **汉化不是一条命令** —— 有 `game/tl/` 走正常路径；没有 tl 目录但游戏是中文的，先扫载荷、只拆引流，保住 `config.replace_text`（删错等于汉化全没）；只有 rpa/rpyc 的包走 strings 收集法，免解包出模板
- **lint 分引擎版本** —— ≥8.0 用 SDK；7.x 的 lint 结论不可信，改用游戏自带的解释器就地验证，改脚本前先备份 `old-game/` 保住存档
- **质检不说「看起来没问题」** —— tl 文件按崩溃级 / 显示级 / 提示级分级；术语锁报 LEAK / DRIFT / MIXED；覆盖对照能抓出「清单里有、tl 里没有」的缺口
- **润色不重润** —— 一轮一批、账本防重复，长跑每两批重读一次判据防同会话漂移，评分走 MQM 抽样
- **收尾能发版** —— Windows / APK / Web 打包；图片烧字默认只读盘点，换不换由你定
- **玩家侧也能用** —— 解包、改存档、解锁画廊（画廊判定看 `_seen_ever` 而不是 `_seen_images`，这点很多工具都搞错）、生成攻略

### 什么时候该装它

- 手上是一个视觉小说游戏，想从提取文本一路做到打包发版
- 汉化完了切不到中文，或者切过去满屏方块、名字栏还是英文
- 同一个人物前后两种译法，审稿审到眼花
- 只拿到 rpa / rpyc，想在不碰原包的前提下先出译文模板
- 要给游戏加个画廊、养成数值、设置项，又不想踩排版和字体的坑
- 想在别人的游戏里解包、改存档、解锁内容，或者整理一份攻略

### 碰到它判错

工具判错、文档和实际不符、命令要绕路，都可以记一条，后面接手的人能看到：

```bash
python renpy/scripts/renpy-tools-cli.py feedback add --kind K --tool T --symptom S
```

### License

MIT
