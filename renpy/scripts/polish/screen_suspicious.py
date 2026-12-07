# -*- coding: utf-8 -*-
"""翻译腔可疑行筛选（局部润色档的"可疑行"定义）。

用法::

    python screen_suspicious.py <tl目录或entries.json> -o candidates.json [--min-score 2]

规则组（在 RULES 里增删即可）：
  翻译腔高频词、书面腔（配套「默认口语化」护栏：单词级「书面词:」前缀 +
  结构级「书面结构:/书面套语」；plan_batches 的分档只数「书面词:」前缀）、
  英文残留、长度比异常、new==old 长句疑似漏翻。
  另有 ORIG_RULES（原文侧信号）：扫**英文原文**的习语词表与句尾省略标记——
  这类问题译文侧语法通顺，中文规则永远抓不到（AfterDark 0.26 三次玩家截图
  反馈均属此类：officially cannot catch a break / sells itself / had reasons
  to.）。命中≠错译，送 AI 对照原文按语用对等裁决。
输出:
  candidates.json —— 可疑行（含 score/hits，锚点齐全可直接回填）
  untranslated.json —— new==old 且像真句子的疑似漏翻
"""
import argparse
import io
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from _say_parse import iter_say_entries, strip_tags

# (正则, 名称, 权重)；命中一次即计分
RULES = [
    (r"的.{0,8}的.{0,8}的.{0,8}的", "的连用≥4", 3),
    (r"作为一个", "作为一个", 2),
    (r"对于.{0,12}来说", "对于…来说", 2),
    (r"是否", "是否", 1),
    (r"的话[，。！？…]", "…的话", 1),
    (r"将会", "将会", 1),
    (r"这(真的|确实)是", "这是强调句", 2),
    (r"哦，?我的天", "哦我的天", 3),
    (r"我(真|是)(的)?不敢相信", "不敢相信直译", 2),
    (r"在这里", "在这里直译", 1),
    (r"发生在.{0,6}身上", "happen to 直译", 2),
    (r"被(?=[\u4e00-\u9fff])", "被动句", 1),
    (r"你(知道|看)，", "you know 直译", 1),
    (r"，不是吗[？?]", "不是吗反问", 2),
    (r"(?<!，)不是吗[？?]", "不是吗反问", 2),
    (r"假设[一它这那你我]|假设我|假设你", "假设句式", 1),
    (r"对此[，。]", "对此直译", 1),
    (r"总而言之", "总而言之", 1),
    (r"[A-Za-z]{4,}", "英文词≥4", 1),
    # 2026-10-27 增补（实测 fixes_003：Dissonance 汉化的典型机翻残留）
    (r"^[A-Za-z]{2,}$", "纯单英文词未译", 4),
    (r"〔[^〕]{1,12}〕", "〔…〕角色标记残留", 3),
    (r"[hH]{2,}", "拟声 hhh 残留", 2),
    # 2026-11-28 增补（书面腔筛查，配套「默认口语化」护栏）：模型润色有向书面腔
    # 漂移的倾向。这些词在口语对白里几乎不该出现，命中即可疑（AI 裁决兜底：
    # 原文本身书面、或语境确需书面词时可判 pass）。高权重＝单命中即成候选；
    # 低权重（1）需与其它规则叠加才过默认阈值，控噪声。
    (r"随即", "书面词:随即", 2),
    (r"不禁", "书面词:不禁", 2),
    (r"顿时", "书面词:顿时", 2),
    (r"颇为", "书面词:颇为", 2),
    (r"愈发|愈加", "书面词:愈发/愈加", 2),
    (r"着实", "书面词:着实", 2),
    (r"俨然", "书面词:俨然", 2),
    (r"予以|加以", "书面词:予以/加以", 2),
    (r"与此同时", "书面词:与此同时", 2),
    (r"然而", "书面词:然而", 1),
    (r"无疑", "书面词:无疑", 1),
    (r"诸如", "书面词:诸如", 1),
    (r"倘若", "书面词:倘若", 1),
    # 2026-11-29 增补（去翻译腔实战高频结构，低权重 1，需叠加才过阈值）：
    # 「进行+双字动词」英式名词化、英语 "in terms of/as regards" 直译的「在…方面」、
    # 学术论文式套语「值得注意的是/总的来说」。这些是 AI 润色「往流畅润」时最爱
    # 冒出来的书面套壳（业界去 AI 味实战反复点名），口语对白里几乎不该出现。
    (r"进行[\u4e00-\u9fff]{2}", "书面结构:进行+动词", 1),
    (r"在[\u4e00-\u9fff]{1,6}方面", "书面结构:在…方面", 1),
    (r"值得注意的是|总的来说|总体而言", "书面套语", 1),
    # 2026-11-29 二次增补（本地 Dissonance 4.4 万条实测 + 去AI味词表交叉验证）。
    # 收录判据：只收「口语绝不会这么说、一看就是书面/直译腔」的词。明确排除那些
    # 其实口语也常用的（竟然/忍不住/片刻/轻轻/恐怕/难怪/而已——加了全是误报）。
    (r"并非", "书面词:并非", 2),        # 48 次/对话 22，"it's not" 直译，口语=不是（最大漏网）
    (r"即便", "书面词:即便", 1),        # 85 次/对话 28，"even if" 直译，口语=就算
    (r"想必", "书面词:想必", 1),        # 21 次/对话 15，"I'm sure" 直译，口语=估计/应该
    (r"若是", "书面词:若是", 1),        # 口语=要是
    (r"凡是", "书面词:凡是", 1),        # 口语=所有/只要
    (r"旋即", "书面词:旋即", 1),        # 润色向书面漂移的高危词（随即已有，旋即更文）
    (r"陡然|骤然", "书面词:陡然/骤然", 1),   # 润色漂移高危（骤然为突然的书面版）
    (r"蓦地|蓦然|倏地|倏然", "书面词:蓦地/倏地", 1),  # 文言骤起词，口语=突然
    # 2026-11-30 增补（AI 套话组，配套「不要 AI 套话」护栏）。参考 Wikipedia
    # 《Signs of AI writing》与中文去 AI 味经验；注意那页自己声明「不是文体指南」，
    # 词表只做候选定位，命中后必须按语域裁决，不自动替换。前缀「AI套话:」独立于
    # 「书面词:」，不参与 plan_batches 的档位统计（避免改既有分档口径）。
    (r"此外[，,]", "AI套话:此外", 2),
    (r"至关重要", "AI套话:至关重要", 2),
    (r"深入探讨|深入剖析", "AI套话:深入探讨", 2),
    (r"充满活力|勃勃生机", "AI套话:充满活力", 2),
    (r"由此可见|不难看出", "AI套话:由此可见", 2),
    (r"具有(?:重要|深远|重大)意义", "AI套话:具有重要意义", 2),
    (r"(?:不仅仅|不只是|不仅是)[\u4e00-\u9fff]{1,15}[，,]\s*而是", "AI套话:不是…而是…", 2),
    (r"不仅[\u4e00-\u9fff]{2,12}而且", "AI套话:不仅…而且…", 1),
    (r"令人叹为观止|令人惊叹不已", "AI套话:叹为观止", 1),
    (r"毋庸置疑|毫无疑问", "AI套话:毋庸置疑", 1),
    (r"众所周知", "AI套话:众所周知", 1),
    (r"深刻地|极大地|充分地|完美地", "AI套话:抽象副词", 1),
    (r"——.*——", "AI套话:破折号≥2", 1),
]

# ---------------------------------------------------------------------------
# 原文侧信号（2026-12-06 增补）：规则只匹配英文原文 o，不动译文判定。
# 动机：习语逐字硬翻与省略式回答的译文在中文侧"语法通顺"，翻译腔/硬性质规则
# 全部漏检——AfterDark 0.26 三次玩家截图反馈（officially cannot catch a break /
# sells itself / "Back then, he still had reasons to."）无一在候选池里。
# 本组规则把嫌疑行送进候选池，AI 审稿时对照原文按语用对等裁决（§12 总纲），
# 不自动替换。词表为易被逐字硬翻的高频习语，随项目反馈持续增补。
# ---------------------------------------------------------------------------
ORIG_RULES = [
    # 句尾动词省略：英语里句尾裸 "to" 几乎只能是省略式回答，省掉的动词靠上文
    # 补全（"He's even smiling." → "he still had reasons to."）。直译必丢指向。
    (r"(?i)\bto\s*[.!?…]*\s*$", "原文侧省略:句尾to", 3),
]
_ORIG_IDIOMS = [
    # 插入语容错：口语常在习语中间插词（catch a fucking break）
    ("catch (a|another|one)(?: \\w+){0,3} break", "catch a break"),
    ("sell(s|ing)? itself", "sells itself"),
    ("elephant in the room", "elephant in the room"),
    ("break a leg", "break a leg"),
    ("piece of cake", "piece of cake"),
    ("bite the bullet", "bite the bullet"),
    ("cold feet", "cold feet"),
    ("ball is in (your|my|his|her|their) court", "ball in your court"),
    ("butterflies in (my|your|his|her|their) (stomach|tummy|belly)", "butterflies in stomach"),
    ("once in a blue moon", "once in a blue moon"),
    ("spill(ed|ing)? the beans", "spill the beans"),
    ("hit(ting)? the books", "hit the books"),
    ("off the hook", "off the hook"),
    ("under the weather", "under the weather"),
    ("beat(ing)? around the bush", "beat around the bush"),
    ("pull(ing)? (my|your|his|her|their) leg", "pull one's leg"),
    ("let the cat out of the bag", "let the cat out of the bag"),
    ("hit(ting)? the (sack|hay)", "hit the sack"),
    ("(throw|threw|thrown|throwing) (me|you|him|her|us|them) under the bus", "throw under the bus"),
    ("on cloud nine", "on cloud nine"),
    ("back to square one", "back to square one"),
    ("the last straw", "the last straw"),
    ("cost(s|ing)? an arm and a leg", "cost an arm and a leg"),
    ("ace up (my|your|his|her) sleeve", "ace up the sleeve"),
    ("read(ing)? between the lines", "read between the lines"),
    ("apple of (my|your|his|her) eye", "apple of my eye"),
    ("burning the midnight oil", "burning the midnight oil"),
    ("hit(ting)? the nail on the head", "hit the nail on the head"),
    ("tak(e|ing) a rain check", "take a rain check"),
    ("cut(ting)? to the chase", "cut to the chase"),
    ("call(ing)? it a day", "call it a day"),
    ("draw(ing|n)? a blank", "draw a blank"),
    ("hang(ing)? in there", "hang in there"),
    ("jump(ing)? the gun", "jump the gun"),
    ("pass(ed|ing)? the buck", "pass the buck"),
    ("the whole nine yards", "the whole nine yards"),
    ("eggs in one basket", "eggs in one basket"),
    ("go(ing)? the extra mile", "go the extra mile"),
    ("miss(ed|ing)? the boat", "miss the boat"),
    ("rain(ing)? on (my|your|his|her) parade", "rain on one's parade"),
    ("steal(ing)? (my|your|his|her) thunder", "steal one's thunder"),
    ("grain of salt", "grain of salt"),
    ("heart on (my|your|his|her) sleeve", "heart on one's sleeve"),
    ("rais(e|ing|ed)? the bar", "raise the bar"),
    ("out of the woods", "out of the woods"),
    ("cry(ing)? over spilled milk", "cry over spilled milk"),
    ("curiosity killed the cat", "curiosity killed the cat"),
    ("grass is (always )?greener", "grass is greener"),
    ("(bite|biting|bitten) off more than (I|you|he|she|we|they) can chew", "bite off more than one can chew"),
    ("skat(e|ing)? on thin ice", "skating on thin ice"),
    ("(give|gimme|giving) (me|him|her|them|us) a break", "give me a break"),
    ("icing on the cake", "icing on the cake"),
    ("walk(ing)? on eggshells", "walking on eggshells"),
    ("in the same boat", "in the same boat"),
    ("peas in a pod", "peas in a pod"),
    ("add(ed|ing)? insult to injury", "add insult to injury"),
    ("method to (my|your|his|her) madness", "method to the madness"),
    ("on the fence", "on the fence"),
    ("through thick and thin", "through thick and thin"),
    ("kill(ed|ing)? two birds with one stone", "kill two birds with one stone"),
    ("a blessing in disguise", "blessing in disguise"),
    ("beat(ing)? a dead horse", "beat a dead horse"),
    ("bark(ing)? up the wrong tree", "barking up the wrong tree"),
    ("throw(ing|n)? in the towel", "throw in the towel"),
    ("learn(ing)? the ropes", "learn the ropes"),
    ("long story short", "long story short"),
    ("water under the bridge", "water under the bridge"),
    ("bite the dust", "bite the dust"),
    ("(cut|cutting) (me|us|him|her|them) some slack", "cut someone some slack"),
]
ORIG_RULES += [(r"(?i)\b" + p + r"\b", "原文侧习语:" + label, 2)
               for p, label in _ORIG_IDIOMS]
MIN_LEN_ENG_RESIDUE = 4
# 英→中译文天然比原文短（实测全库中位数 0.42，19.5% 低于 0.35），把 0.35 当
# 异常会误报掉五分之一的通顺句子——那些被送进 AI 批次后模型判「不用改」，
# 整批空转。下限收到 0.22 才指向真漏翻/截断；权重也从 2 降到 1，避免把
# 1 分级的常见表达（…的话 / 被动句 / 英文词）抬过阈值。
RATIO_LOW, RATIO_HIGH, RATIO_WEIGHT = 0.22, 2.8, 1
# new==old 视为疑似漏翻的最短长度（过短的多为拟声词，应保留）
UNTRANS_MIN_LEN = 8


def entry_score(e):
    """返回 (score, hits, is_untranslated)。"""
    hits, score = [], 0
    t, o = e["trans"], e["orig"]
    for pat, name, w in RULES:
        if re.search(pat, t):
            hits.append(name)
            score += w
    for pat, name, w in ORIG_RULES:
        if re.search(pat, o):
            hits.append(name)
            score += w
    oz = len(re.sub(r"\{[^}]*\}|\s", "", o))
    tz = len(re.sub(r"\{[^}]*\}|\s", "", t))
    ratio = tz / oz if oz else 1.0
    if oz > 0 and (ratio < RATIO_LOW or ratio > RATIO_HIGH):
        hits.append(f"长度比{ratio:.2f}")
        score += RATIO_WEIGHT
    unt = strip_tags(t) == strip_tags(o) and len(strip_tags(t)) > UNTRANS_MIN_LEN \
        and re.search(r"\w\w\s+\w\w", strip_tags(t))
    return score, hits, bool(unt)


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    else:  # pragma: no cover
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="翻译腔可疑行筛选")
    ap.add_argument("source", help="tl 目录或 extract_say 输出的 JSON")
    ap.add_argument("-o", "--out", default="candidates.json")
    ap.add_argument("--min-score", type=int, default=2,
                    help="最低可疑分，默认 2（旧版为 3，会漏掉只命中一条低权重规则的行）")
    args = ap.parse_args()

    src = Path(args.source)
    if src.suffix == ".json":
        entries = json.loads(src.read_text(encoding="utf-8"))
    else:
        entries = list(iter_say_entries(src))

    suspicious, untranslated = [], []
    for e in entries:
        if e["trans"] == "":
            continue
        score, hits, unt = entry_score(e)
        if unt:
            untranslated.append(e)
        if score >= args.min_score:
            e2 = dict(e)
            e2["score"], e2["hits"] = score, hits
            suspicious.append(e2)

    suspicious.sort(key=lambda x: (-x["score"], x["file"], x["line"]))
    Path(args.out).write_text(
        json.dumps(suspicious, ensure_ascii=False, indent=1), encoding="utf-8")
    unt_path = Path(args.out).with_name("untranslated.json")
    Path(unt_path).write_text(
        json.dumps(untranslated, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"可疑行 {len(suspicious)} -> {args.out}")
    print(f"疑似漏翻 {len(untranslated)} -> {unt_path}")


if __name__ == "__main__":
    main()
