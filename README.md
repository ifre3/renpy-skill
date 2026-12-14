# renpy-skill

A one-click utility pack for Ren'Py, featuring features such as translation, debugging, mod handling, creating linear mode mods, and more—integrated with community experiences and including commonly used Python scripts.
一键使用的 Ren'Py 技能包，包含翻译，调试，处理mod，制作线性模式mod等等功能，整合社区经验和包含常用Python脚本。

统一 CLI 入口：`renpy/scripts/renpy-tools-cli.py <子命令> <项目路径>`（`list` 看全部子命令与用途；入口与触发词见 `renpy/SKILL.md`）。脚本清单与数量：`python renpy/scripts/renpy-tools-cli.py docs`。

## Directory structure 目录结构

| 路径 | 作用 |
|------|------|
| `renpy/SKILL.md` | 唯一入口：触发词 → 动作路由、分支判据、注意事项 |
| `renpy/scripts/` | 工具本体（全量清单见 `scripts/INDEX.md`，由 `cli docs --write` 生成） |
| `renpy/references/` | 分场景参考知识（分区轴与命名契约见 `references/README.md`） |
| `renpy/feedback/` | 使用反馈通道（一行一条 JSONL，格式与判据见 `feedback/README.md`） |
| `package.py` | 打包脚本：显式白名单 + 产物自检 + 可复现 sha256 |
| `LICENSE` | MIT |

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