#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""图片烧录文字：rpa 图片上的文字不是字符串，translate 块碰不到；默认只读盘点，替换图片需用户明确授权。

本工具把这件事拆成 AI 可直接命令行驱动的确定性步骤（GUI 只是给人兜底的可选层）：

    python image_text.py scan   <游戏目录>            # 解包 rpa + 多进程检测带烧录文字的帧，出候选表
    python image_text.py scaffold <游戏目录>           # 依候选生成 translations.json 骨架（AI 填译文）
    python image_text.py apply  <游戏目录> --apply     # 按译文配置擦字+叠中文写入 tl 目录（默认试运行）
    python image_text.py gui    <游戏目录>            # 打开可视化确认页（给人用，AI 不需要）

人机分工（对齐根 README 约定 #3）：
- 脚本做确定性部分：解包、索引解密、图像检测、擦字、排版、写盘、备份。
- AI 做判断部分：看候选表判定哪些真有文字、翻译内容、背景类型。
- 用户门：默认只读盘点；`--apply` 前须拿到用户对范围（全部/指定场景/指定帧）的明确同意，未授权只试运行不落盘；首次写入 `.bak` fail-closed + 原子替换。

产物落点（对齐约定 #6）：过程文件（原图/候选表/items）进 <游戏根>/.cache/<yyyymmdd>_image_text/；
交付物（中文替换图）按**相对 game/ 的原路径原样镜像**写进 game/tl/<lang>/（Ren'Py 翻译目录
图片覆盖机制：game/gui/x.png → game/tl/<lang>/gui/x.png），不改原文件、不重打包。

依赖：PIL（Ren'Py SDK 自带；独立环境缺失时降级并如实报告）。多进程仅 scan 用。
判据校准与完整工作流见 references/image_text_translation.md。
"""

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime

try:
    from PIL import Image, ImageDraw, ImageFont, ImageChops
    from io import BytesIO
    _HAS_PIL = True
except ImportError:
    _HAS_PIL = False

_LANG = "schinese"  # 目标语言；后续可参数化
IMAGE_EXT = (".webp", ".png", ".jpg", ".jpeg")


# --------------------------------------------------------------------------- rpa 读取
def _open_rpa(rpa_path):
    """读 RPA 头 + 索引。返回 (file_obj, index, key)。兼容 zlib 压缩索引。"""
    import pickle, zlib
    f = open(rpa_path, "rb")
    magic = f.read(8)
    if magic[:4] != b"RPA-":
        raise ValueError("not an RPA archive: %s" % rpa_path)
    off_s, key_s = f.readline().decode("ascii").strip().split()[:2]
    ioff = int(off_s, 16)
    key = int(key_s, 16)
    f.seek(ioff)
    raw = f.read()
    try:
        index = pickle.loads(zlib.decompress(raw))
    except Exception:
        index = pickle.loads(raw)
    return f, index, key


def _read_img(f, index, key, name):
    ent = index[name][0]
    o, l = ent[0] ^ key, ent[1] ^ key
    f.seek(o)
    return f.read(l)


def _find_rpas(game_dir):
    """game/ 下所有 *.rpa（archive.rpa、patch.rpa…）；没有返回空表。"""
    g = os.path.join(game_dir, "game")
    if not os.path.isdir(g):
        return []
    return [os.path.join(g, n) for n in sorted(os.listdir(g)) if n.lower().endswith(".rpa")]


def _rel(name):
    """rpa 条目 → 相对 game/ 的路径（去掉可能的 game/ 前缀）。"""
    rel = name.replace("\\", "/").lstrip("./")
    if rel.startswith("game/"):
        rel = rel[5:]
    return rel


def _collect_jobs(game_dir, pattern=None):
    """枚举待检测图片：game/ 下散图 + 所有 rpa 条目；同名散图优先（与引擎加载一致）。
    返回 [(name, kind, ref, entry)]，name 是相对 game/ 的路径，apply 直接按它镜像到 tl/<lang>/。"""
    rgx = re.compile(pattern, re.I) if pattern else None
    src = {}
    root = os.path.join(game_dir, "game")
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in ("tl", "cache", "saves", "__pycache__")]
        for fn in files:
            if not fn.lower().endswith(IMAGE_EXT):
                continue
            ap = os.path.join(base, fn)
            rel = os.path.relpath(ap, root).replace("\\", "/")
            src[rel] = ("file", ap, ap)
    for rpa in _find_rpas(game_dir):
        try:
            f, idx, key = _open_rpa(rpa)
            f.close()
        except Exception as ex:
            print("  跳过 %s：%s" % (os.path.basename(rpa), ex))
            continue
        for n in idx:
            if not n.lower().endswith(IMAGE_EXT):
                continue
            rel = _rel(n)
            if rel in src:
                continue
            src[rel] = ("rpa", rpa, n)
    jobs = [(k, src[k][0], src[k][1], src[k][2]) for k in src
            if (rgx.search(k) if rgx else True)]
    jobs.sort()
    return jobs


# --------------------------------------------------------------------------- 检测判据
def _analyze(raw):
    """返回 (bg亮度, 亮字比例, 框宽比, 框高比)。用 C 级 PIL 操作，避免逐像素 Python 循环。"""
    im = Image.open(BytesIO(raw)).convert("RGB")
    tw = 256
    th = max(1, int(im.height * tw / im.width))
    s = im.resize((tw, th), Image.LANCZOS)
    g = s.convert("L")
    hg = g.histogram()
    tot = tw * th
    bg = sum(i * h for i, h in enumerate(hg)) / tot
    bright = sum(hg[90:]) / tot
    mask = g.point(lambda v: 255 if v > 90 else 0)
    box = mask.getbbox()
    bw = bh = 0.0
    if box:
        bw = (box[2] - box[0]) / tw
        bh = (box[3] - box[1]) / th
    return round(bg, 2), round(bright, 5), round(bw, 3), round(bh, 3)


def _is_textcard(bg, bright, bw, bh):
    """判据（真样本 4scene/scareroom bg<10；假样本立绘 bg>27，已校准）：
    极暗背景 + 有孤立亮字 + 非满屏。详见 references/image_text_translation.md。"""
    return bg < 15 and 0.0012 < bright < 0.09 and bw > 0.05


_R = {}
def _raw_of(kind, ref, entry):
    """按 job 取原图字节：散图读盘，rpa 条目走缓存的包句柄。"""
    if kind == "file":
        with open(entry, "rb") as fh:
            return fh.read()
    h = _R.get(ref)
    if h is None:
        h = _open_rpa(ref)
        _R[ref] = h
    f, idx, key = h
    return _read_img(f, idx, key, entry)


def _init_worker():
    _R.clear()


def _work(job):
    name, kind, ref, entry = job
    try:
        raw = _raw_of(kind, ref, entry)
        bg, bright, bw, bh = _analyze(raw)
        cand = _is_textcard(bg, bright, bw, bh)
        return dict(name=name, bg=bg, bright=bright, bw=bw, bh=bh, cand=cand)
    except Exception as ex:
        return dict(name=name, cand=False, error=str(ex)[:80])


def cmd_scan(game_dir, work_dir, keep_images, pattern=None):
    if not _HAS_PIL:
        print("依赖缺失：scan 需要 PIL（Ren'Py SDK 自带）。"); return 2
    if not os.path.isdir(os.path.join(game_dir, "game")):
        print("不是 Ren'Py 游戏根（缺 game/）：%s" % game_dir); return 2
    os.makedirs(work_dir, exist_ok=True)
    jobs = _collect_jobs(game_dir, pattern)
    if not jobs:
        print("没找到可检测的图片（rpa 与 game/ 散图都没有）。"); return 2
    print("待检测图片 %d 张（game/ 散图 + 全部 rpa%s），开始多进程检测..." % (
        len(jobs), "，已按 --pattern 收窄" if pattern else ""))

    from multiprocessing import Pool, cpu_count
    results = []
    t0 = time.time()
    with Pool(min(10, cpu_count()), initializer=_init_worker) as pool:
        for i, res in enumerate(pool.imap_unordered(_work, jobs, chunksize=8)):
            results.append(res)
            if (i + 1) % 400 == 0:
                print("  进度 %d/%d 用时%.0fs 候选%d" % (
                    i + 1, len(jobs), time.time() - t0,
                    sum(1 for r in results if r["cand"])))
    cands = sorted([r for r in results if r["cand"]], key=lambda r: r["name"])

    # 导出候选原图到工作目录，记录文字框（供 scaffold/apply 用）
    orig_dir = os.path.join(work_dir, "originals")
    os.makedirs(orig_dir, exist_ok=True)
    jobs_by_name = {j[0]: j for j in jobs}
    items = []
    for i, r in enumerate(cands):
        _, kind, ref, entry = jobs_by_name[r["name"]]
        raw = _raw_of(kind, ref, entry)
        im = Image.open(BytesIO(raw)).convert("RGB")
        W, H = im.size
        tw = 256; th = max(1, int(H * tw / W))
        s = im.resize((tw, th), Image.LANCZOS)
        box = s.convert("L").point(lambda v: 255 if v > 90 else 0).getbbox() or (0, 0, tw, th)
        sx, sy = W / tw, H / th
        box_orig = [int(box[0]*sx), int(box[1]*sy), int(box[2]*sx), int(box[3]*sy)]
        fn = "img_%02d.webp" % i
        if keep_images:
            im.save(os.path.join(orig_dir, fn), quality=92)
        # 联系表缩略图
        t = im.copy(); t.thumbnail((360, 360))
        items.append(dict(id=i, name=r["name"], short=os.path.basename(r["name"]),
                          file=fn, w=W, h=H, box=box_orig, bg=r["bg"]))
    _R.clear()

    # 出候选联系表（AI 看图判定用）
    _make_contact_sheet(items, work_dir, orig_dir)
    with open(os.path.join(work_dir, "candidates.json"), "w", encoding="utf-8") as o:
        json.dump(items, o, ensure_ascii=False, indent=1)
    print("\n完成：%d 张候选 → %s" % (len(items), work_dir))
    print("下一步：AI 看 contact_*.jpg 判定哪些真有文字，再跑 scaffold 生成译文骨架。")
    return 0


def _make_contact_sheet(items, work_dir, orig_dir):
    cols = 5; tw, th = 300, 175; lab = 26; per = 30
    for pg in range((len(items) + per - 1) // per):
        chunk = items[pg*per:(pg+1)*per]
        rows = (len(chunk) + cols - 1) // cols
        sheet = Image.new("RGB", (cols*tw, rows*(th+lab)), (22, 22, 22))
        d = ImageDraw.Draw(sheet)
        for j, it in enumerate(chunk):
            p = os.path.join(orig_dir, it["file"])
            if not os.path.isfile(p):
                continue
            im = Image.open(p).convert("RGB"); im.thumbnail((tw-4, th-4))
            x = (j % cols) * tw; y = (j // cols) * (th + lab)
            sheet.paste(im, (x+2, y+2))
            d.text((x+3, y+th), it["short"][:34], fill=(255, 255, 255))
        sheet.save(os.path.join(work_dir, "contact_%02d.jpg" % pg), quality=85)


# --------------------------------------------------------------------------- scaffold
def cmd_scaffold(game_dir, work_dir):
    p = os.path.join(work_dir, "candidates.json")
    if not os.path.isfile(p):
        print("先跑 scan。找不到 %s" % p); return 2
    items = json.load(open(p, encoding="utf-8"))
    out = []
    for it in items:
        x0, y0, x1, y1 = it["box"]
        bh = y1 - y0
        size = max(48, min(int(bh * 0.45), 900))
        out.append(dict(file=it["file"], name=it["name"], text="", box=it["box"],
                        size=size, bgtype=("black" if it["bg"] < 15 else "soft"), use=False))
    tp = os.path.join(work_dir, "translations.json")
    with open(tp, "w", encoding="utf-8") as o:
        json.dump(out, o, ensure_ascii=False, indent=2)
    print("译文骨架：%s（%d 帧）。AI 填 text / 设 use=true / 调 box、size、bgtype。" % (tp, len(out)))
    return 0


# --------------------------------------------------------------------------- apply
def _pick_font(path, size):
    try:
        return ImageFont.truetype(path, size)
    except Exception:
        return ImageFont.load_default()


def _find_font(game_dir):
    """在游戏 Fonts/ 下找中文字体；找不到让 PIL 用默认（会警告）。"""
    fd = os.path.join(game_dir, "game", "Fonts")
    if os.path.isdir(fd):
        for n in os.listdir(fd):
            if n.lower().endswith((".ttf", ".otf")) and any(
                    k in n.lower() for k in ("sourcehan", "noto", "wqy", "simhei", "simsun", "msyh", "droid")):
                return os.path.join(fd, n)
        for n in os.listdir(fd):
            if n.lower().endswith((".ttf", ".otf")):
                return os.path.join(fd, n)
    return None


def _out_path(game_dir, name, lang):
    """按相对 game/ 的原路径原样镜像到 tl/<lang>/（官方覆盖规则，见 translation.html）：
    images/ui/title.png → game/tl/schinese/images/ui/title.png；
    gui/main_menu.png   → game/tl/schinese/gui/main_menu.png。
    路径不镜像就静默回退原图，所以这里不做任何归类改名。"""
    parts = [p for p in _rel(name).split("/") if p not in ("", ".", "..")]
    if not parts:
        raise ValueError("图片路径为空：%r" % name)
    return os.path.join(game_dir, "game", "tl", lang, *parts)


def _erase_and_draw(im, item, font_path):
    x0, y0, x1, y1 = item["box"]
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(im.width, x1), min(im.height, y1)
    mode = item.get("bgtype", "black")
    if mode == "black":
        ImageDraw.Draw(im).rectangle([x0, y0, x1, y1], fill=(0, 0, 0))
    elif mode == "soft":
        px = im.load()
        ref = max(0, y0 - 25)
        strip = [px[x, ref] for x in range(x0, x1)]
        for y in range(y0, y1):
            t = (y - y0) / max(1, y1 - y0)
            for j, x in enumerate(range(x0, x1)):
                r, g, b = strip[j]
                px[x, y] = (int(r*(1-0.3*t)), int(g*(1-0.3*t)), int(b*(1-0.3*t)))
    # mode == 'none'：不清字，仅叠字
    d = ImageDraw.Draw(im)
    lines = item["text"].split("\n")
    size = item.get("size", 64)
    font = _pick_font(font_path, size)
    longest = max(lines, key=len)
    bb = d.textbbox((0, 0), longest, font=font)
    tw = bb[2] - bb[0]
    maxw = x1 - x0
    if tw > maxw * 0.94:
        size = max(16, int(size * maxw * 0.94 / tw))
        font = _pick_font(font_path, size)
    lh = int(size * 1.25)
    yy = (y0 + y1) // 2 - lh * len(lines) // 2
    for ln in lines:
        bb = d.textbbox((0, 0), ln, font=font)
        lw = bb[2] - bb[0]
        d.text(((x0+x1)//2 - lw//2, yy), ln, font=font, fill=(255, 255, 255),
               stroke_width=max(1, size//24), stroke_fill=(0, 0, 0))
        yy += lh
    return im


def cmd_apply(game_dir, work_dir, lang, do_apply):
    if not _HAS_PIL:
        print("依赖缺失：apply 需要 PIL。"); return 2
    tp = os.path.join(work_dir, "translations.json")
    if not os.path.isfile(tp):
        print("先跑 scan 和 scaffold。找不到 %s" % tp); return 2
    cfg = [c for c in json.load(open(tp, encoding="utf-8"))
           if c.get("use") and c.get("text", "").strip()]
    if not cfg:
        print("translations.json 里没有 use=true 且填了 text 的帧。"); return 2
    orig_dir = os.path.join(work_dir, "originals")
    font = _find_font(game_dir)
    print("将处理 %d 帧，目标语言 %s，字体 %s" % (len(cfg), lang, font or "PIL默认(可能缺中文字形)"))
    if not do_apply:
        print("【试运行】未写入。加 --apply 才落盘。预览清单：")
        for c in cfg:
            print("  %-40s -> %s" % (os.path.basename(c["name"]), c["text"].replace("\n", "/")))
        return 0
    made = 0
    for c in cfg:
        src = os.path.join(orig_dir, c["file"])
        if not os.path.isfile(src):
            print("  跳过(原图缺失) %s" % c["file"]); continue
        op = _out_path(game_dir, c["name"], lang)
        os.makedirs(os.path.dirname(op), exist_ok=True)
        if os.path.exists(op) and not os.path.exists(op + ".bak"):
            import shutil
            shutil.copy2(op, op + ".bak")  # fail-closed：备份失败会抛异常
        im = Image.open(src).convert("RGB")
        im = _erase_and_draw(im, c, font)
        tmp = op + ".tmp"
        im.save(tmp, "WEBP", quality=95)
        os.replace(tmp, op)  # 原子替换
        made += 1
        print("  写入 %s" % os.path.relpath(op, game_dir))
    print("\n完成 %d 张中文替换图。重启游戏进对应过场生效（运行中实例不热加载）。" % made)
    return 0


# --------------------------------------------------------------------------- gui
def cmd_gui(game_dir, work_dir):
    """给用户兜底的可视化确认页（本地静态服务）。AI 不需要走这条路。"""
    editor = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))), "assets", "image_text_editor", "index.html")
    if not os.path.isfile(editor):
        print("未找到 GUI 资源：%s" % editor)
        print("GUI 是可选层；AI 请直接用 scan + scaffold + apply。")
        return 2
    import http.server, functools, webbrowser
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=os.path.dirname(editor))
    port = 8899
    try:
        httpd = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    except OSError:
        # 端口占用则随机端口
        httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        port = httpd.server_address[1]
    url = "http://127.0.0.1:%d/index.html" % port
    print("GUI 确认页是可选层；AI 走 CLI（scan→scaffold→apply）更快。")
    print("已启动本地服务：%s" % url)
    print("在页面里选工作目录的 candidates.json 与 originals/，导出 translations.json 后运行 apply --apply。")
    print("按 Ctrl+C 结束服务。")
    try:
        webbrowser.open(url)
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已结束。")
    finally:
        httpd.server_close()
    return 0


# --------------------------------------------------------------------------- CLI
def main(argv=None):
    ap = argparse.ArgumentParser(description="Ren'Py 图片烧录文字汉化（translate 块碰不到的图片字）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("scan", help="检测 rpa/散图中带烧录文字的图片")
    p.add_argument("game_dir"); p.add_argument("--work-dir", default=None,
                   help="过程目录，默认 <游戏根>/.cache/<日期>_image_text")
    p.add_argument("--keep-images", action="store_true", help="导出候选原图（默认导出，供 apply 用）")
    p.add_argument("--pattern", default=None,
                   help="只扫路径匹配该正则的图（大项目收窄用，如 '4scene' 或 'gui/'）")

    p = sub.add_parser("scaffold", help="依候选生成 translations.json 译文骨架")
    p.add_argument("game_dir"); p.add_argument("--work-dir", default=None)

    p = sub.add_parser("apply", help="按译文配置批量出图（默认试运行）")
    p.add_argument("game_dir"); p.add_argument("--work-dir", default=None)
    p.add_argument("-l", "--lang", default=_LANG)
    p.add_argument("--apply", action="store_true", help="真正落盘；缺省只试运行")

    p = sub.add_parser("gui", help="打开可视化确认页（给人用）")
    p.add_argument("game_dir"); p.add_argument("--work-dir", default=None)

    ns = ap.parse_args(argv)
    wd = ns.work_dir
    if not wd:
        stamp = datetime.now().strftime("%Y%m%d")
        wd = os.path.join(ns.game_dir, ".cache", stamp + "_image_text")
    if ns.cmd == "scan": return cmd_scan(ns.game_dir, wd, True, ns.pattern)
    if ns.cmd == "scaffold": return cmd_scaffold(ns.game_dir, wd)
    if ns.cmd == "apply": return cmd_apply(ns.game_dir, wd, ns.lang, ns.apply)
    if ns.cmd == "gui": return cmd_gui(ns.game_dir, wd)
    return 2


if __name__ == "__main__":
    sys.exit(main())
