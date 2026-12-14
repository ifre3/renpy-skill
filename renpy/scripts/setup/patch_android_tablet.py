#!/usr/bin/env python3
"""
安卓平板模式打包工具
====================
修改 Ren'Py SDK 的安卓变体选择逻辑，强制所有安卓设备使用 "tablet/medium" 变体，
绕过 "phone/small" 变体的字幕截断等兼容性问题。

用法：
    python patch_android_tablet.py apply      # 应用补丁（强制平板模式）
    python patch_android_tablet.py restore    # 恢复原始逻辑
    python patch_android_tablet.py status     # 查看当前状态

原理：
    Ren'Py 在安卓上根据屏幕对角线决定变体：
      - 低于阈值 → phone / small 变体（手机端字幕易截断）
      - 达到阈值 → tablet / medium 变体（平板端显示正常）
    阈值随引擎版本变化：Ren'Py 8.5 及更早为 6 英寸，8.6 起为 6.95 英寸。
    本脚本不写死阈值——按 main.py 里实际的 `if diag >= X:` 匹配并保留原值，
    补丁只用标记注释记录，restore 时按记录还原。

前提：
    脚本按 <SDK>/renpy/main.py 的相对布局定位 SDK_DIR（取本文件上两级目录），
    因此必须先拷贝到 Ren'Py SDK 根目录（或其下一级子目录）内运行，
    直接在本 skill 的 scripts/setup/ 下运行无法定位 SDK。
"""

import os
import re
import sys
import shutil

# ── 路径 ──────────────────────────────────────────────────────────
SDK_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAIN_PY = os.path.join(SDK_DIR, "renpy", "main.py")
BACKUP_SUFFIX = ".tablet_patch.bak"

# ── 匹配文本 ──────────────────────────────────────────────────────
# 不写死阈值：6（≤8.5）/ 6.95（8.6+）都见过，未来还可能再变。
# 只认「表→中、else→phone/small」这个结构，缩进和行尾注释允许差异。
_ORIGINAL_RE = re.compile(
    r"(?P<indent>[ \t]*)if diag >= (?P<threshold>\d+(?:\.\d+)?):[ \t]*\r?\n"
    r"(?P=indent)[ \t]+renpy\.config\.variants\.insert\(0, \"tablet\"\)[^\r\n]*\r?\n"
    r"(?P=indent)[ \t]+renpy\.config\.variants\.insert\(0, \"medium\"\)[^\r\n]*\r?\n"
    r"(?P=indent)else:[ \t]*\r?\n"
    r"(?P=indent)[ \t]+renpy\.config\.variants\.insert\(0, \"phone\"\)[^\r\n]*\r?\n"
    r"(?P=indent)[ \t]+renpy\.config\.variants\.insert\(0, \"small\"\)[^\r\n]*"
)

# 用于检测补丁是否已应用的标记（前缀匹配，兼容早期补丁写下的注释）
PATCH_MARKER = "# [PATCHED] Always use tablet variant"

_PATCHED_RE = re.compile(
    r"(?P<indent>[ \t]*)# \[PATCHED\] Always use tablet variant[^\r\n]*\r?\n"
    r"(?P=indent)# Original threshold: (?P<threshold>\d+(?:\.\d+)?) inches[^\r\n]*\r?\n"
    r"(?P=indent)[ \t]*renpy\.config\.variants\.insert\(0, \"tablet\"\)[^\r\n]*\r?\n"
    r"(?P=indent)[ \t]*renpy\.config\.variants\.insert\(0, \"medium\"\)[^\r\n]*"
)


class PatchError(Exception):
    """main.py 结构与预期不符，或已应用/未应用状态不匹配。"""


def _newline(text):
    return "\r\n" if "\r\n" in text else "\n"


def build_patched_block(indent, threshold, nl):
    """把原始 else 分支替换成「无条件 tablet/medium」，并记录原阈值。"""
    return nl.join([
        f"{indent}# [PATCHED] Always use tablet variant to bypass phone/small layout issues.",
        f"{indent}# Original threshold: {threshold} inches. Run 'python tools/patch_android_tablet.py restore' to revert.",
        f"{indent}renpy.config.variants.insert(0, \"tablet\")  # type: ignore",
        f"{indent}renpy.config.variants.insert(0, \"medium\")  # type: ignore",
    ])


def build_original_block(indent, threshold, nl):
    """按记录的阈值还原原始 if/else 结构（无备份时的恢复路径）。"""
    inner = indent + "    "
    return nl.join([
        f"{indent}if diag >= {threshold}:",
        f"{inner}renpy.config.variants.insert(0, \"tablet\")  # type: ignore",
        f"{inner}renpy.config.variants.insert(0, \"medium\")  # type: ignore",
        f"{indent}else:",
        f"{inner}renpy.config.variants.insert(0, \"phone\")  # type: ignore",
        f"{inner}renpy.config.variants.insert(0, \"small\")  # type: ignore",
    ])


def patch_text(content):
    """返回 (补丁后的文本, 原阈值)。已补丁或结构不符时抛 PatchError。"""
    if PATCH_MARKER in content:
        raise PatchError("补丁已应用，无需重复操作。")

    m = _ORIGINAL_RE.search(content)
    if not m:
        raise PatchError(
            "无法在 main.py 中找到目标代码块，"
            "可能是 SDK 版本不匹配或已被手动修改。"
        )

    threshold = m.group("threshold")
    patched = build_patched_block(m.group("indent"), threshold, _newline(content))
    return content[:m.start()] + patched + content[m.end():], threshold


def restore_text(content):
    """返回还原后的文本。已补丁但缺阈值记录时抛 PatchError（交给备份）。"""
    m = _PATCHED_RE.search(content)
    if not m:
        raise PatchError("无法恢复：找不到带阈值记录的补丁代码块。")

    original = build_original_block(
        m.group("indent"), m.group("threshold"), _newline(content))
    return content[:m.start()] + original + content[m.end():]


# ── 核心函数 ──────────────────────────────────────────────────────
def read_file(path):
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def write_file(path, content):
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(content)


def backup(path):
    """创建备份（不覆盖已有备份）。"""
    bak = path + BACKUP_SUFFIX
    if not os.path.exists(bak):
        shutil.copy2(path, bak)
        print(f"  ✔ 备份已创建: {bak}")
    else:
        print(f"  · 备份已存在: {bak}（跳过）")


def restore_from_backup(path):
    """从备份恢复。"""
    bak = path + BACKUP_SUFFIX
    if not os.path.exists(bak):
        return False
    shutil.copy2(bak, path)
    os.remove(bak)
    return True


def is_patched(content):
    return PATCH_MARKER in content


def apply():
    if not os.path.exists(MAIN_PY):
        print(f"  ✘ 未找到 {MAIN_PY}")
        sys.exit(1)

    content = read_file(MAIN_PY)

    try:
        patched, threshold = patch_text(content)
    except PatchError as e:
        print(f"  ✘ {e}")
        if "已应用" not in str(e):
            print("    请检查文件内容后重试；需临时应用可手动改 main.py。")
        sys.exit(1)

    backup(MAIN_PY)
    write_file(MAIN_PY, patched)
    print(f"  ✔ 补丁已应用（原阈值 {threshold} 英寸）！"
          f"所有安卓设备将使用 tablet/medium 变体。")
    print("  ⚠ 重新打包 APK 后生效。")


def restore():
    if not os.path.exists(MAIN_PY):
        print(f"  ✘ 未找到 {MAIN_PY}")
        sys.exit(1)

    content = read_file(MAIN_PY)

    if not is_patched(content):
        print("  · 补丁尚未应用，无需恢复。")
        return

    # 优先从备份恢复（最安全，也覆盖早期无阈值记录的补丁）
    if restore_from_backup(MAIN_PY):
        print("  ✔ 已从备份文件恢复原始代码。")
        return

    # 无备份时按补丁里记录的阈值反向还原
    try:
        restored = restore_text(content)
    except PatchError as e:
        print(f"  ✘ {e}")
        print("    无备份且缺 `# Original threshold:` 记录——"
              "请从 SDK 压缩包重新解压 main.py，或手动补回 if/else。")
        sys.exit(1)

    write_file(MAIN_PY, restored)
    print("  ✔ 已通过反向替换恢复原始代码。")


def extract_threshold(content):
    """状态展示用：读出当前文件里的阈值（补丁记的原值或原始判断）。"""
    m = _PATCHED_RE.search(content) or _ORIGINAL_RE.search(content)
    return m.group("threshold") if m else None


def status():
    if not os.path.exists(MAIN_PY):
        print(f"  ✘ 未找到 {MAIN_PY}")
        sys.exit(1)

    content = read_file(MAIN_PY)
    bak = MAIN_PY + BACKUP_SUFFIX
    threshold = extract_threshold(content)

    if is_patched(content):
        print("  状态: ✅ 已补丁（平板模式）")
        if threshold:
            print(f"  原阈值: {threshold} 英寸（restore 按此还原）")
        print(f"  备份: {'存在' if os.path.exists(bak) else '不存在'}")
    else:
        print("  状态: ❌ 未补丁（原始逻辑）")
        print(f"  阈值: {threshold + ' 英寸' if threshold else '未识别（结构可能已变）'}")


# ── 入口 ──────────────────────────────────────────────────────────
def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        print(__doc__)
        sys.exit(0 if len(sys.argv) > 1 else 1)

    action = sys.argv[1]

    if action == "apply":
        print("━━━ 应用安卓平板模式补丁 ━━━")
        apply()
    elif action == "restore":
        print("━━━ 恢复安卓变体原始逻辑 ━━━")
        restore()
    elif action == "status":
        print("━━━ 安卓平板模式状态 ━━━")
        status()
    else:
        print(f"未知操作: {action}")
        print("可用操作: apply, restore, status")
        sys.exit(1)


if __name__ == "__main__":
    main()