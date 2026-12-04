// Codex, 2026-12-04. Transcribed frozen GSC-01 grammar data by Antigravity (Gemini 4 Neon). Source blob b3db51ceb989971306f85f77a2fe0a50e606e6b5 (MIT).
package oa.fusion.language

internal data class GrammarRule(val id: String, val lhs: String, val rhs: List<String>, val head: Int, val roles: List<String>, val kind: String, val weight: Double)

internal object FrozenRules {
    val ASPECT_PARTICLES = setOf(
        "了", "着", "过",
    )
    val DE_ADNOMINAL = setOf(
        "的",
    )
    val DE_ADVERBIAL = setOf(
        "地",
    )
    val COPULAS = setOf(
        "不是", "就是", "是",
    )
    val EXIST_POSS = setOf(
        "有", "没有",
    )
    val PASSIVE_MARKERS = setOf(
        "被",
    )
    val DISPOSAL_MARKERS = setOf(
        "将", "把",
    )
    val END_PUNCT = setOf(
        "!", "?", "。", "！", "？",
    )
    val COORD_CONJ = setOf(
        "与", "以及", "及", "和",
    )
    val OUT_OF_SCOPE_CONJ = setOf(
        "但是", "假如", "可是", "因为", "如果", "尽管", "并且", "所以", "既然", "由于",
        "而且", "若", "虽然", "那么",
    )
    val QUOTE_MARKS = setOf(
        "\"", ":", "‘", "’", "“", "”", "「", "」", "：",
    )
    val CLAUSE_COMMAS = setOf(
        ",", ";", "，", "；",
    )
    val LOC_PREPS = setOf(
        "于", "从", "到", "在", "往", "朝", "沿", "沿着",
    )
    val OBL_PREPS = setOf(
        "为", "同", "向", "对", "按", "按照", "替", "根据", "用", "由",
        "给", "跟", "通过",
    )
    val LOCALIZERS = setOf(
        "上", "上方", "上面", "下", "下方", "下面", "东", "中", "之上", "之下",
        "之中", "之间", "以内", "以外", "侧", "内", "前", "前边", "北", "南",
        "右", "右边", "后", "后边", "外", "外面", "左", "左边", "底", "旁",
        "旁边", "背后", "西", "边", "里", "里面", "附近", "面前", "顶",
    )
    val DEMONSTRATIVES_CLF = setOf(
        "另", "各", "哪", "某", "此", "每", "该", "这", "那",
    )
    val DEMONSTRATIVES_BARE = setOf(
        "全部", "各", "所有", "本", "某", "此", "每", "该", "这个", "这些",
        "这些个", "那个", "那些",
    )
    val DEMONSTRATIVES_PRON = setOf(
        "这", "这些", "这儿", "这里", "那", "那些", "那儿", "那里",
    )
    val LOCATION_PRONS = setOf(
        "彼处", "此处", "这儿", "这里", "那儿", "那里",
    )
    val TIME_WORDS = setOf(
        "一向", "一直", "上午", "上周", "上月", "下午", "下周", "下月", "中午", "今天",
        "今年", "今日", "今早", "偶尔", "傍晚", "凌晨", "刚", "刚刚", "刚才", "前天",
        "午后", "即将", "去年", "后天", "后来", "向来", "周末", "夜间", "始终", "将要",
        "已", "已经", "常常", "年底", "当时", "总是", "日前", "早就", "早已", "早年",
        "早晨", "明天", "明年", "明日", "昨天", "昨日", "昨晚", "晚上", "曾", "曾经",
        "月初", "月底", "有时", "本周", "本月", "正", "正午", "正在", "此前", "每周",
        "每天", "每年", "每月", "深夜", "清早", "清晨", "现在", "白天", "目前", "立刻",
        "立即", "经常", "近日", "近期", "近来", "随即", "随后", "马上", "黄昏",
    )
    val DEGREE_WORDS = setOf(
        "不十分", "不够", "不大", "不太", "不很", "不怎么", "不算", "十分", "太", "尤其",
        "很", "挺", "更", "更加", "最", "最为", "有些", "有点", "极为", "极其",
        "格外", "比较", "特别", "略", "略微", "相当", "稍微", "蛮", "越发", "较",
        "较为", "非常", "颇",
    )
    val COMMON_CLASSIFIERS = setOf(
        "丝", "个", "串", "件", "份", "位", "具", "册", "列", "副",
        "包", "匹", "卷", "双", "句", "只", "台", "名", "员", "回",
        "场", "块", "型", "堆", "堵", "声", "壶", "处", "头", "套",
        "字", "宗", "家", "对", "封", "尊", "尾", "层", "届", "峰",
        "幅", "幢", "度", "座", "张", "截", "户", "所", "扇", "批",
        "把", "捆", "排", "支", "期", "本", "朵", "杆", "束", "条",
        "杯", "枚", "枝", "架", "栋", "株", "根", "桶", "棵", "次",
        "款", "步", "段", "汪", "滴", "点", "片", "班", "瓶", "番",
        "盏", "盒", "盘", "碗", "碟", "种", "站", "章", "笔", "筐",
        "管", "箱", "篇", "篮", "簇", "类", "粒", "级", "线", "组",
        "缕", "罐", "群", "羽", "股", "艘", "节", "行", "袋", "起",
        "趟", "路", "轮", "辆", "遍", "道", "门", "间", "队", "阵",
        "面", "页", "顶", "项", "顿", "领", "颗",
    )
    val PURE_ADVERBIALS = setOf(
        "一同", "一定", "一起", "一齐", "也", "也许", "互相", "仅", "仅仅", "仍",
        "仍然", "依旧", "偏偏", "其实", "再", "几乎", "刚好", "到底", "却", "又",
        "只", "各自", "同样", "大概", "大约", "就", "居然", "彼此", "必定", "必然",
        "总算", "恰好", "或许", "才", "果然", "正好", "的确", "相互", "确实", "究竟",
        "竟", "竟然", "简直", "纷纷", "终于", "肯定", "至多", "至少", "还", "逐渐",
        "都", "陆续", "难道", "顺便",
    )
    val strictClosed = mapOf(
        "的" to setOf("DE"),
        "地" to setOf("DEADV"),
        "得" to emptySet(),
        "了" to setOf("ASP"),
        "过" to setOf("ASP"),
        "着" to setOf("ASP"),
        "被" to setOf("BEI"),
        "把" to setOf("BA", "CLF"),
        "向" to setOf("PREP"),
        "从" to setOf("PREP"),
        "按照" to setOf("PREP"),
        "根据" to setOf("PREP"),
        "通过" to setOf("PREP", "VERB"),
        "在" to setOf("PREP", "VERB"),
        "是" to setOf("COP"),
        "就是" to setOf("COP"),
        "不是" to setOf("COP"),
        "有" to setOf("EXV"),
        "没有" to setOf("EXV", "NEG"),
        "不" to setOf("NEG"),
        "没" to setOf("NEG"),
        "未" to setOf("NEG"),
        "未曾" to setOf("NEG"),
        "并未" to setOf("NEG"),
        "并不" to setOf("NEG"),
        "并非" to setOf("NEG"),
        "别" to setOf("NEG"),
        "勿" to setOf("NEG"),
        "从未" to setOf("NEG"),
        "尚未" to setOf("NEG"),
        "光" to setOf("ADV", "N"),
    )
    val rules = listOf(
        GrammarRule("gsc-np-atom", "NP", listOf("N"), 0, listOf("head"), "NP", 0.0),
        GrammarRule("gsc-qp-num-clf", "QP", listOf("NUM", "CLF"), 0, listOf("num", "clf"), "MOD", 0.12),
        GrammarRule("gsc-dp-det-clf", "DP", listOf("DET", "CLF"), 0, listOf("det", "clf"), "MOD", 0.14),
        GrammarRule("gsc-dp-det-qp", "DP", listOf("DET", "QP"), 0, listOf("det", "qp"), "MOD", 0.16),
        GrammarRule("gsc-dp-det-bare", "DP", listOf("DET_BARE"), 0, listOf("det"), "MOD", 0.02),
        GrammarRule("gsc-np-det", "NP", listOf("DP", "NP"), 1, listOf("demonstrative", "head"), "NP", 0.1),
        GrammarRule("gsc-np-qty", "NP", listOf("QP", "NP"), 1, listOf("quantity", "head"), "NP", 0.1),
        GrammarRule("gsc-ap-deg-adj", "ADJ", listOf("DEG", "ADJ"), 1, listOf("degree", "head"), "ADJ", 0.05),
        GrammarRule("gsc-ap-adj-de", "APD", listOf("ADJ", "DE"), 0, listOf("adj", "marker"), "MOD", 0.12),
        GrammarRule("gsc-np-adj-de", "NP", listOf("APD", "NP"), 1, listOf("attribute", "head"), "NP", 0.12),
        GrammarRule("gsc-np-adj-bare", "NP", listOf("ADJ", "NP"), 1, listOf("attribute", "head"), "NP", -0.06),
        GrammarRule("gsc-owner-de", "OWN", listOf("NP", "DE"), 0, listOf("possessor", "marker"), "MOD", 0.1),
        GrammarRule("gsc-np-owner", "NP", listOf("OWN", "NP"), 1, listOf("possessor", "head"), "NP", 0.14),
        GrammarRule("gsc-np-noun-attr", "NP", listOf("N", "NP"), 1, listOf("attribute", "head"), "NP", -0.42),
        GrammarRule("gsc-np-loc", "NP", listOf("NP", "LOC"), 0, listOf("head", "localizer"), "NP", 0.12),
        GrammarRule("gsc-np-join-l", "NP_J", listOf("NP", "JOIN"), 0, listOf("left", "marker"), "MOD", 0.0),
        GrammarRule("gsc-np-coord", "NP", listOf("NP_J", "NP"), 0, listOf("left", "right"), "NP", -0.08),
        GrammarRule("gsc-pp-prep-np", "PP", listOf("PREP", "NP"), 1, listOf("prep", "np"), "PP", 0.12),
        GrammarRule("gsc-adv-adj-de", "ADVP", listOf("ADJ", "DEADV"), 0, listOf("head", "marker"), "MOD", 0.14),
        GrammarRule("gsc-adv-adv-de", "ADVP", listOf("ADV", "DEADV"), 0, listOf("head", "marker"), "MOD", 0.12),
        GrammarRule("gsc-v-verb", "V", listOf("VERB"), 0, listOf("head"), "PRED", 0.0),
        GrammarRule("gsc-v-adj", "V", listOf("ADJ"), 0, listOf("head"), "PRED", -0.1),
        GrammarRule("gsc-v-aspect", "V", listOf("V", "ASP"), 0, listOf("head", "aspect"), "PRED", 0.14),
        GrammarRule("gsc-v-neg", "V", listOf("NEG", "V"), 1, listOf("negation", "head"), "PRED", 0.12),
        GrammarRule("gsc-v-vol", "V", listOf("VOL", "V"), 1, listOf("volition", "head"), "PRED", 0.14),
        GrammarRule("gsc-v-mod", "V", listOf("MOD", "V"), 1, listOf("modal", "head"), "PRED", 0.12),
        GrammarRule("gsc-v-negmod", "V", listOf("NEGMOD", "V"), 1, listOf("negmod", "head"), "PRED", 0.14),
        GrammarRule("gsc-v-time", "V", listOf("TIME", "V"), 1, listOf("time", "head"), "PRED", 0.08),
        GrammarRule("gsc-v-deg", "V", listOf("DEG", "V"), 1, listOf("degree", "head"), "PRED", 0.1),
        GrammarRule("gsc-v-advp", "V", listOf("ADVP", "V"), 1, listOf("manner", "head"), "PRED", 0.12),
        GrammarRule("gsc-v-manner-adj", "V", listOf("ADJ_ADV", "V"), 1, listOf("manner", "head"), "PRED", 0.02),
        GrammarRule("gsc-v-adv", "V", listOf("ADV", "V"), 1, listOf("adverbial", "head"), "PRED", 0.04),
        GrammarRule("gsc-v-pp-pre", "V", listOf("PP", "V"), 1, listOf("pp", "head"), "PRED", 0.1),
        GrammarRule("gsc-v-pp-post", "V", listOf("V", "PP"), 0, listOf("head", "pp"), "PRED", 0.06),
        GrammarRule("gsc-cop-base", "COP_P", listOf("COP"), 0, listOf("head"), "PRED", 0.08),
        GrammarRule("gsc-cop-neg", "COP_P", listOf("NEG", "COP_P"), 1, listOf("negation", "head"), "PRED", 0.1),
        GrammarRule("gsc-cop-time", "COP_P", listOf("TIME", "COP_P"), 1, listOf("time", "head"), "PRED", 0.06),
        GrammarRule("gsc-cop-adv", "COP_P", listOf("ADV", "COP_P"), 1, listOf("adverbial", "head"), "PRED", 0.04),
        GrammarRule("gsc-cop-mod", "COP_P", listOf("MOD", "COP_P"), 1, listOf("modal", "head"), "PRED", 0.08),
        GrammarRule("gsc-exv-base", "EXV_P", listOf("EXV"), 0, listOf("head"), "PRED", 0.08),
        GrammarRule("gsc-exv-neg", "EXV_P", listOf("NEG", "EXV_P"), 1, listOf("negation", "head"), "PRED", 0.08),
        GrammarRule("gsc-exv-time", "EXV_P", listOf("TIME", "EXV_P"), 1, listOf("time", "head"), "PRED", 0.06),
        GrammarRule("gsc-exv-adv", "EXV_P", listOf("ADV", "EXV_P"), 1, listOf("adverbial", "head"), "PRED", 0.04),
        GrammarRule("gsc-exv-mod", "EXV_P", listOf("MOD", "EXV_P"), 1, listOf("modal", "head"), "PRED", 0.08),
        GrammarRule("gsc-exv-vol", "EXV_P", listOf("VOL", "EXV_P"), 1, listOf("volition", "head"), "PRED", 0.08),
        GrammarRule("gsc-vp-obj", "VP", listOf("V", "NP"), 0, listOf("predicate", "object"), "VP", 0.22),
        GrammarRule("gsc-vp-cop", "VP", listOf("COP_P", "NP"), 0, listOf("predicate", "object"), "VP", 0.24),
        GrammarRule("gsc-vp-exist", "VP", listOf("EXV_P", "NP"), 0, listOf("predicate", "object"), "VP", 0.24),
        GrammarRule("gsc-vp-pp-post", "VP", listOf("VP", "PP"), 0, listOf("vp", "pp"), "VP", 0.08),
        GrammarRule("gsc-ba-np", "BA_NP", listOf("BA", "NP"), 1, listOf("marker", "theme"), "MOD", 0.1),
        GrammarRule("gsc-vp-ba", "VP", listOf("BA_NP", "V"), 1, listOf("theme_pp", "predicate"), "VP", 0.24),
        GrammarRule("gsc-bei-np", "BEI_NP", listOf("BEI", "NP"), 1, listOf("marker", "agent"), "MOD", 0.1),
        GrammarRule("gsc-vp-bei-agent", "VP", listOf("BEI_NP", "V"), 1, listOf("agent_pp", "predicate"), "VP", 0.24),
        GrammarRule("gsc-vp-bei-bare", "VP", listOf("BEI", "V"), 1, listOf("marker", "predicate"), "VP", 0.18),
        GrammarRule("gsc-vp-voice-neg", "VP", listOf("NEG", "VP"), 1, listOf("negation", "vp"), "VP", 0.1),
        GrammarRule("gsc-vp-voice-time", "VP", listOf("TIME", "VP"), 1, listOf("time", "vp"), "VP", 0.08),
        GrammarRule("gsc-vp-voice-mod", "VP", listOf("MOD", "VP"), 1, listOf("modal", "vp"), "VP", 0.1),
        GrammarRule("gsc-vp-voice-vol", "VP", listOf("VOL", "VP"), 1, listOf("volition", "vp"), "VP", 0.1),
        GrammarRule("gsc-vp-voice-adv", "VP", listOf("ADV", "VP"), 1, listOf("adverbial", "vp"), "VP", 0.04),
        GrammarRule("gsc-clause-svo", "CLAUSE", listOf("NP", "VP"), 1, listOf("subject", "vp"), "CLAUSE", 0.26),
        GrammarRule("gsc-clause-sv", "CLAUSE", listOf("NP", "V"), 1, listOf("subject", "predicate"), "CLAUSE", 0.08),
        GrammarRule("gsc-clause-time-front", "CLAUSE", listOf("TIME", "CLAUSE"), 1, listOf("time", "clause"), "CLAUSE", 0.05),
        GrammarRule("gsc-clause-pp-front", "CLAUSE", listOf("PP", "CLAUSE"), 1, listOf("pp", "clause"), "CLAUSE", 0.03),
        GrammarRule("gsc-clause-end", "CLAUSE", listOf("CLAUSE", "END"), 0, listOf("clause", "punct"), "CLAUSE", 0.04),
    )
    val knownRules = rules.associateBy { it.id }
}
