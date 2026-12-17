# renpy-skill

给 AI Agent 用的 Ren'Py 视觉小说技能包：汉化、检查、打包、解包、攻略，都在同一个入口里。

Ren'Py 的麻烦不在于难，而在于碎。一个汉化项目跑下来要碰的东西太多了——tl 文件的引号奇偶、译文里混进变量导致一换语言就崩、字体缺字显示成方块、角色名忘了汉化、同一个人物在第三章叫露西第七章叫鲁茜、手上只有 rpa 却没有源码。这些社区里都有答案，只是散在老帖子和别人的踩坑记录里，而且经常互相矛盾。

这个仓库把它们收在一起：让 AI 自己判断该走哪条路，也让它知道什么时候该停下来问你。

## 装（30 秒）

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

## 先跑一次

不管接下来要做什么，先让它把能检查的都检查一遍。这一步只读，不会动你的项目：

```bash
python renpy/scripts/renpy-tools-cli.py all <游戏目录> -l schinese
```

跑不了的项会说明为什么跳过、接下来该补什么。查出问题时退出码是 1，代表「有问题」，不是「程序炸了」。需要机器可读的结果时加 `--json`。

## 它解决的是这些具体的事

- **汉化一个 galgame** —— 提取、翻译、润色、质检、术语统一、字体、打包，一条链走完；术语表定稿前它会停下来问你
- **汉化完了出问题** —— 切不到中文、切过去满屏方块、名字栏还是英文、同一人物前后译名不一致，各有对应的检查
- **只有 rpa / rpyc** —— 用 strings 收集法免解包出译文模板，不破坏原包
- **要发版** —— Windows / APK / Web 打包，lint 放在前面
- **玩家侧** —— 解包、改存档、解锁画廊、生成攻略
- **自己在写游戏** —— 画廊、养成数值、设置项、字体排版的现成做法和坑

具体命令和判据没有写在这里，都在 `renpy/SKILL.md`（触发词怎么映射到动作、什么条件该换路）和 `renpy/references/`（按场景分册）里。

## 为什么可以放心让它动项目

写盘默认是不做的。所有检查先只读，确认要改才加 `--apply`；图片里的文字属于资产级改动，会先出一份盘点清单等你同意。

引擎版本它会先认。7.x 上的 lint 结论不可信，这种情况改用游戏自带的解释器就地验证；8.0 以上才走 SDK。

判错的时候不猜。每条结论背后都有对应的参考文档和回归用例，而不是「看起来应该没问题」。

它也不替你出美术资源，不替你决定术语怎么翻。

## 碰到它判错

工具判错、文档和实际不符、命令要绕路，都可以记一条，后面接手的人能看到：

```bash
python renpy/scripts/renpy-tools-cli.py feedback add --kind K --tool T --symptom S
```

## 维护约定

读者只有 AI，所以只留「会漂的东西」和「AI 自己发现不了的东西」。

1. **新增/删除/改名脚本** → 脚本自己声明 `CHECKER`（检查器）或加进 `shared/tool_registry.py` 一行（要 CLI 暴露时）→ `python renpy/scripts/renpy-tools-cli.py docs --write`。清单与目录树都是生成的，没有第二个地方要抄。
2. **文档里不写数字**：用例数/子命令数/检查项数用 `cli docs` 现算；`test_conventions.py` 会拦住写死的计数。
3. **独立脚本（不进门面的 `scripts/*/*.py`）必须二选一**：要么有回归（`tests/test_*.py`），要么在对应分组 README 里标「实验性 + 失效模式 + 为什么不能当验收」。两者都没有 = 半入库，谁都说不清它能不能用。
4. **改了 `scripts/`** → `cd renpy/scripts/tests && python -m unittest discover`，提交前 `python package.py --check`。
5. **新增 reference** → 挂进 SKILL.md 索引对应分区（否则一致性测试会拦）。
6. **根目录不放未声明文件**：进 `package.py` 白名单、进 `.gitignore`，或移进 `tmp/` / `docs/` / `cache/`。评估报告一律 `docs/`（本机留档，不入 git）。
7. **踩到坑 → 记一条**：工具判错/漏判、文档与实际不符、命令要绕，用 `python renpy/scripts/renpy-tools-cli.py feedback add --kind K --tool T --symptom S` 落盘（只写模式，不写项目数据）。接手长任务前 `feedback list --tail 5`；`feedback stats` 里同类 ≥2 条才是系统性问题，单条只当线索、不据此改判定口径。
8. 变更历史以 `git log` 为准——不再维护手写 CHANGELOG。

## License

MIT
