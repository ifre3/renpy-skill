#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""润色判据的唯一权威来源（已否决做法 + 语用维度三问）。

这份清单只列**已被判定不采用**的做法，防止后续润色又回到旧思路上去；
``plan_batches.py`` 直接导入并渲染进每批 prompt，提示词与代码不会各说各话。
维护时往 ``BANNED_PRACTICES`` / ``PRAGMATIC_CHECKS`` 里增删即可，不用改模板正文。
"""

#: 已否决的做法（id 仅作简短标识，不参与 prompt 标签输出）。
BANNED_PRACTICES = (
    {
        "id": "keep_rate_decides",
        "zh": "拿保留率/改动率当目标（为证明有价值而强行多改；判据：不顺才改）",
    },
    {
        "id": "punct_mechanical",
        "zh": "机械全量替换标点（半角/省略号/感叹号按语境逐处判断，不靠全局替换）",
    },
    {
        "id": "idiom_blanket",
        "zh": "四字格一律换白话（约定俗成的该留就留）",
    },
    {
        "id": "persona_uniform",
        "zh": "全篇统一口语化（语域跟随角色：教授/贵族/官僚/古人可偏书面）",
    },
    {
        "id": "multi_pass",
        "zh": "同一批做两轮以上润色（一轮定稿；返工只针对明确判错的条目）",
    },
    {
        "id": "auto_pickup_edit",
        "zh": "把脚本挑出来的候选行当作「必须改」的清单（候选只是线索）",
    },
)

#: 语用维度（默认精要展开：维度名 + 一句话抓手；详细示例只在本地参考资料里看）。
PRAGMATIC_CHECKS = (
    ("话轮衔接", "答句跟没接住上一句的话头/语气？有没有各自硬接？",
     "A：「你先别挂。」B 原译：「我没挂。」→「我这不还接着呢么。」"),
    ("隐含信息不显化", "原文的潜台词/留白有没有被解释穿了？",
     "把没说出口的动机、心理活动直接补成明说，就是过度解释。"),
    ("潜台词与言外之意", "字面之下的警告、试探、敷衍听不听得出来？",
     "威胁翻成陈述、试探翻成疑问句语气丢失，都属于潜台词抹平。"),
    ("言外之意与言后行为", "这句话在这个场合是想达成什么效果（拒绝/讽刺/求饶）？",
     "礼貌拒绝说成生硬命令，语气功能就变了。"),
    ("文化默认", "有没有把目标语读者默认懂的背景当成需要解释的异国事物？",
     "日常称谓、校园常识按目标语习惯对等转换，不保留生硬的源语视角注释。"),
    ("礼貌与面子", "敬语/亲疏/上下级距离翻没了还是拉错了？",
     "晚辈对长辈的随意口吻、上级对下级的轻描淡写，都容易把面子距离翻丢。"),
    ("双关语", "谐音/语义双关能不能用目标语同机制重造（词义双关换意象双关）？",
     "翻不了就直译保情节；**绝不加「谐音梗/此处双关」括注解释**。"),
    ("角色声音标记", "口头禅、句尾语气词、特定自称是不是全剧统一？",
     "句尾「啦/咯/嘛」、自称「本姑娘/人家」这类标记要全剧一致，不能这页有那页没。"),
    ("语用预设可及性", "后文才揭开的伏笔、称呼、身世有没有被提前点破？",
     "英文代词 it/that 含混、中文被迫换名词时，确认不会提前剧透。"),
)

#: 审稿裁决基准（精要）：依据 GB/T 19682-2005《翻译服务译文质量要求》基本要求
#: （4.1 忠实原文 / 4.2 术语统一 / 4.3 行文通顺；5.2.1 专名用惯用译名、无惯用译名可自定）
#: 与 MQM 核心错误类型（Mistranslation / Omission / Addition / Untranslated / Terminology / Inconsistency / Register）。
REVIEW_RUBRIC = (
    "判级顺位：语义忠实（GB/T 19682 4.1）> 术语统一（4.2）> 行文通顺（4.3）；为通顺改掉原意不算改对。",
    "错译四型（MQM Accuracy）：Mistranslation 错译、Omission 漏译、Addition 无中生有、Untranslated 外文残留；只修，不加戏。",
    "专名争议按顺位定：术语表命中 > 全书既有高频译法 > 目标语惯用译名/规范写法 > 新定并同步进 glossary.json；同批必须一致。",
    "称呼/口吻看语域与关系（MQM Register/Inconsistency）：性别、敬称、亲疏按角色身份来，不按译者偏好。",
)

#: 每批注入的三问（精要形态，细节留在本地说明文档里）。
PRAGMATIC_QUESTIONS = (
    "1. **话轮**：这句有没有接住上一句的话头和语气？接话的语气落差对不对？",
    "2. **留白**：原文没明说的潜台词/弦外之音，有没有被我画蛇添足解释出来？",
    "3. **声音**：语域和句尾习惯像不像这个角色在此刻的身份、情绪与关系距离？",
)


def banned_for_prompt():
    """渲染成 prompt 段落：渲染处给「永不执行」上下文。"""
    return [f"- {b['zh']}" for b in BANNED_PRACTICES]


def pragmatics_for_prompt(detailed=False):
    """渲染语用维度清单；``detailed=True`` 时附精短示例（默认只给维度名与一句话抓手）。"""
    if detailed:
        return [f"- **{name}**：{question}（例：{example}）" for name, question, example in PRAGMATIC_CHECKS]
    return [f"- **{name}**：{question}" for name, question, _ in PRAGMATIC_CHECKS]


def pragmatic_questions_for_prompt():
    """渲染每批注入的语用三问（精要默认）。"""
    return list(PRAGMATIC_QUESTIONS)


def review_rubric_for_prompt():
    """渲染审稿裁决基准（精要，只进 review 模式 prompt）。"""
    return [f"- {line}" for line in REVIEW_RUBRIC]
