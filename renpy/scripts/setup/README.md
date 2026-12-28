# setup/ — 项目适配与打包环境（写入类）

> 本组多为「AI 顺手调用的适配小工具」（`--apply` 才落盘 + 首次 `.bak`），全局安全网见 [../README.md](../README.md)，全量清单见 [../INDEX.md](../INDEX.md)。

| 脚本 | 用途 |
|------|------|
| `setup_i18n.py` | 多语言基础设施（生成 tl/ 目录、语言 Screen、字体配置） |
| `switch_default_language.py` | 切换默认语言 |
| `fix_lang_button.py` | 修复语言按钮写死 / 缺目标语言项（默认试运行，`--apply` 落盘） |
| `add_fonts.py` | 字体添加：复制到 fonts/ + 更新字体配置 |
| `setup_fonts.py` | 字体适配（detect / config / fallback / list） |
| `add_performance_panel.py` | 可调节性能面板，`--remove` 移除 |
| `remove_translated.py` | 移除文件名 `_translated` 重复后缀 |
| `urm_install.py` | URM 安装/卸载/体检（不代下载，`--apply` 才落盘） |
| `patch_android_tablet.py`(.bat) | 安卓平板适配补丁（须拷入 SDK 内运行；按实际阈值匹配，兼容 8.5 的 6 英寸与 8.6 的 6.95 英寸） |

`patch_android_tablet.py` / `urm_install.py` 有契约测试（`tests/test_sdk_compat.py`、
`tests/test_urm_install.py`）；其余脚本的安全网是「默认试运行 + `--apply` 落盘 + 首次 `.bak`」，
改动后请做**试运行（核对清单）→ `--apply` 落盘（确认 `.bak`）→ 用 `.bak` 回滚后再试运行**三连验证。
