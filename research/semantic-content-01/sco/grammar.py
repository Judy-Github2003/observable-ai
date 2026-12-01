"""SC01 Grammar production and GE03 compilation. Codex, 2026-12-01."""

from collections import defaultdict
import re
from sfo.runtime_rules import entries as foundation_entries

from .semantic_defs import SemanticDefs


PROFILE = "zh-Hans-Mandarin-Modern"
PREFIX = "OA:SC01:G:"
DEFS = "OA:SC01:DEF:"
EVIDENCE = "OA:SC01:TEACHER:GRAMMAR:"


LEXICAL_MARKERS = {
    "DEM": {"这": "PROXIMAL", "那": "DISTAL", "这些": "PROXIMAL_PLURAL", "那些": "DISTAL_PLURAL",
            "本": "CURRENT", "该": "PREVIOUSLY_SPECIFIED"},
    "LOC": {"里": "INTERIOR", "外": "EXTERIOR", "上": "UPPER", "下": "LOWER", "旁": "BESIDE",
            "前": "FRONT", "后": "BEHIND", "中": "INTERIOR", "附近": "NEAR", "之间": "BETWEEN",
            "内": "INTERIOR", "里面": "INTERIOR", "外面": "EXTERIOR", "旁边": "BESIDE"},
    "QUANT": {"每": "UNIVERSAL", "所有": "UNIVERSAL", "一些": "SOME", "任何": "FREE_CHOICE",
              "许多": "MANY", "少数": "MINORITY"},
    "DEG": {"很": "HIGH", "非常": "VERY_HIGH", "太": "EXCESS", "十分": "VERY_HIGH", "有点": "SLIGHT",
            "特别": "VERY_HIGH", "更": "INCREASE", "比较": "RELATIVELY_HIGH", "不太": "BELOW_HIGH",
            "格外": "ABOVE_USUAL", "相当": "HIGH", "越来越": "INCREASING", "最": "MAXIMUM"},
    "PREP_LOC": {"在": "AT"},
    "PREP_ORIGIN": {"从": "FROM", "自": "FROM"},
    "PREP_DEST": {"向": "TOWARD", "往": "TOWARD", "到": "TO"},
    "PREP_ROUTE": {"经过": "VIA", "通过": "VIA", "沿着": "ALONG", "顺着": "ALONG"},
    "PREP_INSTR": {"用": "WITH_TOOL", "借助": "WITH_TOOL"},
    "PREP_WITH": {"同": "WITH", "跟": "WITH", "和": "WITH"},
    "PREP_BENEF": {"替": "FOR", "为": "FOR"},
    "PREP_ABOUT": {"关于": "ABOUT", "就": "ABOUT"},
    "PATH": {"进": "ENTER", "出": "EXIT", "回": "RETURN", "到": "REACH", "过": "CROSS",
             "上": "ASCEND", "下": "DESCEND", "进去": "ENTER_AWAY", "进来": "ENTER_TOWARD",
             "出去": "EXIT_AWAY", "出来": "EXIT_TOWARD", "回去": "RETURN_AWAY", "回来": "RETURN_TOWARD",
             "过来": "CROSS_TOWARD", "过去": "CROSS_AWAY", "上去": "ASCEND_AWAY", "下来": "DESCEND_TOWARD",
             "上来": "ASCEND_TOWARD", "下去": "DESCEND_AWAY"},
    "PROG": {"正在": "PROGRESSIVE", "正": "PROGRESSIVE", "在": "PROGRESSIVE"},
    "FUT": {"将": "PROSPECTIVE", "将要": "PROSPECTIVE", "快要": "IMMINENT", "即将": "IMMINENT"},
    "ABILITY": {"能": "ABILITY", "能够": "ABILITY", "可以": "ABILITY"},
    "ADV": {"仍然": "continuation", "还": "continuation", "仍": "continuation", "又": "repeat",
            "再": "repeat", "已经": "change", "已": "change", "经常": "frequency", "常常": "frequency",
            "往往": "frequency", "总是": "frequency", "慢慢": "manner", "悄悄": "manner",
            "认真": "manner", "仔细": "manner", "迅速": "manner", "突然": "scalar", "忽然": "scalar"},
    "INITIAL": {"最初": "INITIAL", "起初": "INITIAL", "原先": "INITIAL"},
    "FINAL": {"最后": "FINALLY", "最终": "FINALLY", "后来": "LATER"},
    "FINISH": {"了": "CHANGE_OF_STATE"},
    "POSE": {"站": "STANDING", "坐": "SEATED", "躺": "LYING", "住": "RESIDENT"},
    "EMOTIVE": {"啊": "EXCLAMATION", "啦": "REPORTED_CHANGE", "呢": "TOPIC_CONTINUATION"},
    "TOPIC": {"至于": "TOPIC", "说起": "TOPIC"},
    "EQ": {"一样": "EQUAL", "相同": "EQUAL"},
    "DIFF": {"不同": "DIFFERENT", "不一样": "DIFFERENT"},
    "SUBEQ": {"不如": "INFERIOR", "不及": "INFERIOR", "没有": "INFERIOR"},
    "DELTA": {"得多": "LARGE_DIFFERENTIAL", "一点": "SMALL_DIFFERENTIAL", "一些": "SMALL_DIFFERENTIAL"},
    "OPT": {"还是": "ALTERNATIVE"},
    "OR": {"或者": "ALTERNATIVE", "或": "ALTERNATIVE"},
    "UNLESS": {"除非": "UNLESS"},
    "EXCEPT": {"除了": "EXCEPT"},
    "NEC_IF": {"只有": "NECESSARY_CONDITION"},
    "NEC_THEN": {"才": "NECESSARY_CONDITION"},
    "SUF_IF": {"只要": "SUFFICIENT_CONDITION"},
    "SUF_THEN": {"就": "SUFFICIENT_CONDITION"},
    "ELSE": {"否则": "OTHERWISE", "不然": "OTHERWISE"},
    "BEFORE_EVENT": {"以前": "BEFORE", "之前": "BEFORE", "前": "BEFORE"},
    "AFTER_EVENT": {"以后": "AFTER", "之后": "AFTER", "后": "AFTER"},
    "BOUNDARY_FROM": {"自从": "SINCE", "从": "SINCE"},
    "BOUNDARY_UNTIL": {"直到": "UNTIL", "到": "UNTIL"},
    "PARALLEL": {"同时": "SIMULTANEOUS"},
    "PART1": {"一边": "PARALLEL_DURATIVE", "一面": "PARALLEL_DURATIVE"},
    "BOTH1": {"既": "JOINT"},
    "BOTH2": {"又": "JOINT"},
    "EITHER1": {"要么": "EXCLUSIVE", "不是": "EXCLUSIVE"},
    "EITHER2": {"要么": "EXCLUSIVE", "就是": "EXCLUSIVE"},
    "EXPLANATION": {"也就是说": "ELABORATION", "换句话说": "ELABORATION"},
    "HOWEVER": {"然而": "CONTRAST", "不过": "CONTRAST", "反而": "COUNTER_EXPECTATION"},
    "FOCUS_ONLY": {"只": "EXCLUSIVE_FOCUS", "仅": "EXCLUSIVE_FOCUS"},
    "FOCUS_EVEN": {"甚至": "SCALAR_FOCUS"},
    "FOCUS_ALL": {"都": "DISTRIBUTIVE_FOCUS", "全都": "DISTRIBUTIVE_FOCUS"},
    "RESTATE": {"更正": "CORRECTION", "不对": "CORRECTION", "准确地说": "CORRECTION"},
    "FIN": {"而已": "LIMITATIVE", "罢了": "LIMITATIVE"},
    "DEG_DE": {"得": "ASSESSMENT"},
    "COMPL_DEV": {"地": "MANNER_SUFFIX"},
    "DATE_Y": {"年": "year"},
    "DATE_M": {"月": "month"},
    "DATE_D": {"日": "day", "号": "day"},
    "DATE_CUE": {"于": "AT", "在": "AT"},
    "DATE_POST": {"以来": "SINCE", "前": "BEFORE", "后": "AFTER"},
    "DUR_UNIT": {"天": "DAY", "周": "WEEK", "小时": "HOUR", "分钟": "MINUTE",
                 "秒钟": "SECOND", "个月": "MONTH", "年": "YEAR"},
    "UNITS": {"公里": "KM", "千米": "KM", "米": "M", "厘米": "CM", "公分": "CM",
              "千克": "KG", "公斤": "KG", "克": "GRAM", "升": "L", "毫升": "ML"},
    "MEASURE": {"长": "LENGTH", "高": "LENGTH", "宽": "LENGTH", "重": "MASS", "容量": "VOLUME"},
    "CHANGE": {"成为": "BECOME", "变成": "BECOME", "变为": "BECOME"},
    "SERVES": {"担当": "SERVE_AS", "担任": "SERVE_AS", "作为": "SERVE_AS", "任": "SERVE_AS"},
    "AGENT_PREP": {"由": "SOURCE_AGENT"},
    "RESEMBLE": {"像": "SIMILE", "仿佛": "SIMILE"},
    "NEG_ALT": {"不是": "CORRECTIVE_CONTRAST"},
    "POS_ALT": {"而是": "CORRECTIVE_CONTRAST"},
    "POT_YES": {"得": "ABILITATIVE"},
    "POT_NO": {"不": "INABILITATIVE"},
    "POT_RESULT": {"完": "完", "到": "到", "开": "开"},
    "FINAL_EST": {"着呢": "DURATIVE_EMPHATIC", "来了": "ARRIVAL_STATE"},
}
MARKER_INDEX = defaultdict(list)
for category, words in LEXICAL_MARKERS.items():
    for spelling, value in words.items():
        MARKER_INDEX[spelling[0]].append((spelling, category, value))

DECIMAL = re.compile(r"[0-9０-９零〇一二三四五六七八九两十]{1,4}")
HAN_DIGITS = dict(zip("零〇一二三四五六七八九两", "001234567892"))
HAN_TRANSLATION = str.maketrans(HAN_DIGITS)


def calendar_number(text):
    if "十" in text:
        ten, one = text.split("十") if text.count("十") == 1 else ("", "")
        if len(ten) > 1 or len(one) > 1 or text.count("十") != 1:
            return None
        return (int(ten.translate(HAN_TRANSLATION)) if ten else 1) * 10 + (
            int(one.translate(HAN_TRANSLATION)) if one else 0)
    return int(text.translate(HAN_TRANSLATION))


def install_lexical(chart, text):
    """Retain competing closed-class meanings with source-backed Class IDs."""
    for start, char in enumerate(text):
        digits = DECIMAL.match(text, start)
        if digits is not None and (start == 0 or not DECIMAL.fullmatch(text[start - 1])):
            end = digits.end()
            value = calendar_number(digits[0])
            if value is not None:
                key = "OA:SC01:FUNCTION:NUMERIC_LITERAL"
                yield chart.Edge(start, end, "CALNUM",
                                 chart.Value("CALNUM", {"surface": digits[0], "span": [start, end], "value": value,
                                                       "evidence_ids": [EVIDENCE + "numeric-composition"]}),
                                 lexeme_id=key)
        if char in "我你您":
            first_person = char == "我"
            for surface in ((char + "们", char) if text.startswith(char + "们", start) and char != "您" else (char,)):
                end = start + len(surface)
                deixis = "speaker" if first_person else "addressee"
                identity = f"OA:SC01:FUNCTION:PERSON:{surface}"
                entity = deixis.upper() + ("_GROUP" if len(surface) > 1 else "")
                nominal = {"kind": "nominal", "head": surface, "id": entity, "entity_type": "person",
                           "entity_class": "person", "span": [start, end], "sense_id": identity, "modifiers": [],
                           "quantity": None, "classifier": None, "deixis": deixis,
                           "evidence_ids": [EVIDENCE + "function-word"], "plural": len(surface) > 1}
                yield chart.Edge(start, end, "NP", chart.Value("NP", nominal), (("entity_type", "person"),),
                                 lexeme_id=identity, sense_id=identity)
        for spelling, category, value in MARKER_INDEX.get(char, ()):
            if not text.startswith(spelling, start):
                continue
            end = start + len(spelling)
            identity = f"OA:SC01:FUNCTION:{category}:{spelling}"
            data = {"surface": spelling, "span": [start, end], "value": value, "feature": value,
                    "class_id": identity, "evidence_ids": [EVIDENCE + "function-word"]}
            if category == "POSE":
                data["predicate"] = spelling
            yield chart.Edge(start, end, category, chart.Value(category, data), lexeme_id=identity,
                             sense_id=identity)


def entries():
    original = [{**rule, "def_id": "OA:SF01:DEF:" + rule["operation"], "effects": ["READ_ONLY"],
                 "origin": "SF01", "priority": -2 if rule["operation"] == "nominal_location" else 0}
                for rule in foundation_entries()]
    inherited_operations = {row["operation"] for row in original}
    new = []

    def add(short, lhs, slots, operation, family, meaning, positive, negative, /, *, typed=None,
            output=None, priority=0, **params):
        new.append({"grammar_id": PREFIX + short, "version": "1.0.0", "lhs": lhs,
                    "slots": slots.split(), "operation": operation, "family": family,
                    "language_profile": PROFILE, "level": "SEMANTIC_CONSTRUCTION", "effects": ["READ_ONLY"],
                    "origin": "SC01", "def_id": ("OA:SF01:DEF:" if operation in inherited_operations else DEFS) + operation,
                    "params": params,
                    "typed": typed or {}, "output": output or {},
                    "evidence_ids": [EVIDENCE + short], "priority": priority, "meaning": meaning,
                    "examples": [positive], "counterexamples": [negative]})

    n = {"entity_type": "$head_type"}
    person = {"entity_type": "person"}
    location = {"entity_type": "location"}
    positive_nominal = {"entity_type": ("person", "thing", "organization", "location")}
    add("genitive", "NP", "NP DE NP", "possessive_nominal", "nominal",
        "限制性属格名词短语。属主进入名词描述。", "小明的书", "小明的", typed={2: n}, output=n)
    add("pointing", "NP", "DEM NP", "deixis_nominal", "nominal",
        "指示词限定后续名词描述并保留远近状态。", "这些书", "这些打开", typed={1: n}, output=n)
    add("pointing-classifier", "NP", "DEM CL NP", "deixis_nominal", "quantity",
        "指示词和量词组成定指描述。", "那本书", "那本杯子", typed={2: n}, output=n, head=2)
    add("region", "NP", "NP LOC", "nominal_region", "spatial",
        "由有界空间锚和方位词计算局部位置。", "桌子旁边", "小明里面", output=location, priority=1)
    add("region-de", "NP", "NP DE LOC", "nominal_region", "spatial",
        "把带属格标记的空间锚保留为方位关系参数。", "盒子的里面", "小李的里面", output=location, de=True)
    add("quantifier-classifier", "NP", "QUANT CL NP", "quantifier_nominal", "quantity",
        "量词限制量化名词的个体域。", "每本书", "每只书", typed={2: n}, output=n, head=2)
    add("quantifier-mass", "NP", "QUANT NP", "quantifier_nominal", "quantity",
        "不依赖具体基数的全体或部分名词域。", "许多书", "许多那本书", typed={1: n}, output=n, head=1)
    add("graded-quality", "VP", "DEG ADJ", "adjectival_property", "property",
        "程度副词修饰可断言的属性。", "盒子很大", "盒子很拿走", adjective=1, degree=0, priority=2)
    add("quality-clause", "S", "NP ADJ", "property_clause", "property",
        "直接对主语断言可分级性质。", "盒子大", "很盒子", adjective=1, priority=-1)
    add("graded-attributive", "NP", "DEG ADJ DE NP", "graded_attributive", "property",
        "程度成分位于限制性名词属性描述内部。", "很大的盒子", "很大的", typed={3: n}, output=n)
    add("copula", "S", "NP IS NP", "nominal_copula", "copula",
        "名词类描述在系词补语中对主语分类。", "小明是学生", "小明是打开", typed={0: positive_nominal})
    add("negative-copula", "S", "NP NOTIS NP", "nominal_copula", "copula",
        "否定明确作用于系词归类命题。", "小明不是学生", "不是是学生", negate=True, priority=1)
    add("possession", "S", "NP HAVE NP", "possession", "ownership",
        "有表示归属或持有者所带的对象。", "小明有书", "书有书", typed={0: person})
    add("continued-negative-possession", "S", "NP ADV OP NP", "possession", "ownership",
        "持续算子作用于没有持有关系的命题。", "小明仍然没有书", "小明突然没有书",
        typed={0: person}, target=3, negation=2, strict=True, continuation=1)
    add("absent-possession", "S", "NP OP NP", "possession", "ownership",
        "带‘没有’时以缺失持有解释，避免词法重复分解。", "小明没有书", "小明不书", typed={0: person}, target=2, negation=1, strict=True)
    add("presentational-posture", "S", "NP POSE ASPECT NP", "presentational", "existential",
        "位置主位引介处于姿势或静态放置状态的个体。", "桌前站着小明", "桌前吃着小明",
        typed={0: location}, location=0, predicate=1, introduced=3, aspect=2)
    add("presentational-posture-open", "S", "NP POSE NP", "presentational", "existential",
        "无显式体标记时，位置主位介绍所处实体但不蕴含形成时点。", "桌前站小明", "桌前吃小明",
        typed={0: location}, location=0, predicate=1, introduced=2)
    add("located-posture", "S", "NP POSE NP LOC", "motion_posture", "spatial",
        "位置宾语为静态姿势 (如坐在等) 提供参照区域。", "小明站门口前", "小明吃门口前",
        alignment="POSITION")
    add("spatial-positional", "S", "NP AT NP LOC", "anchored_position", "spatial",
        "显式在字介词短语的方位词提供地点区。", "杯子在木匣里", "杯子在小明里", priority=2)
    add("bare-motion-path", "VP", "PATH NP", "directional_motion", "motion",
        "路径类指定移动方向，参照地点来自右项。", "小明出教室", "小明出苹果",
        typed={1: location}, path=0, destination=1)
    add("motion-path-aspect", "VP", "PATH ASPECT NP", "directional_motion", "motion",
        "带完成体标记的趋向事件保留地点论元。", "小明进了教室", "小明进了苹果",
        typed={2: location}, path=0, destination=2, aspect=1)
    add("deictic-path", "VP", "PATH", "directional_motion", "motion",
        "复合趋向可无显式目的地，保留说话双方的指向。", "小明出来", "小明出",
        path=0, implicit=True, priority=-1)
    add("directional-complement", "VP", "VT PATH NP", "directional_motion", "motion",
        "使移动谓词接收路径补语和主题。", "小明搬进箱子", "小明喜欢进箱子", path=1, theme=2, verb=0)
    add("directional-location", "VP", "BA NP VT PATH NP", "directional_motion", "motion",
        "把字句的对象进入由趋向补语缩窄的目标位置。", "小明把盒子搬进教室", "小明把盒子喜欢进教室",
        typed={4: location}, path=3, destination=4, theme=1, verb=2, priority=1)
    add("directional-topic", "VP", "BA NP VT PATH", "directional_motion", "motion",
        "把字对象沿趋向改变位置，地点口语中可不显化。", "小明把盒子搬出去", "小明把盒子喜欢出去",
        path=3, theme=1, verb=2, implicit=True, priority=1)
    add("passive-directional", "S", "NP BEI NP VT PATH NP", "directional_motion", "motion",
        "被动使移动结构将首项绑定到主题而不是施动者。", "盒子被小明搬进教室", "盒子被小明喜欢进教室",
        typed={5: location}, path=4, destination=5, subject=2, theme=0, verb=3)
    add("go-locative-adjunct", "VP", "PREP_LOC NP VP", "event_adjunct", "adverbial",
        "地点附加于事件并与谓词固有地点分开。", "小明在学校读书", "小明在苹果读书",
        marker=0, target=1, verb=2, role="location", typed={1: location})
    add("origin-adjunct", "VP", "PREP_ORIGIN NP VP", "event_adjunct", "adverbial",
        "来源短语限定运动或转移的起点。", "小明从学校带走书", "小明从苹果带走书",
        marker=0, target=1, verb=2, role="origin", typed={1: location})
    add("destination-adjunct", "VP", "PREP_DEST NP VP", "event_adjunct", "adverbial",
        "向/往地点短语标记移动目标而不是处所状态。", "小明向学校走", "小明向苹果走",
        marker=0, target=1, verb=2, role="destination", typed={1: location})
    add("route-adjunct", "VP", "PREP_ROUTE NP VP", "event_adjunct", "adverbial",
        "经由路径的地点不等同目的地。", "小明经过公园走", "小明经过苹果走",
        marker=0, target=1, verb=2, role="route", typed={1: location})
    add("instrument-adjunct", "VP", "PREP_INSTR NP VP", "event_adjunct", "adverbial",
        "用具限定实施方式，保留为事件工具附加语。", "小明用笔写信", "小明用小李写信",
        marker=0, target=1, verb=2, role="instrument", typed={1: {"entity_type": "thing"}})
    add("companion-adjunct", "VP", "PREP_WITH NP VP", "event_adjunct", "adverbial",
        "共同参与者没有自动接管主谓语义角色。", "小明跟小李读书", "小明跟杯子读书",
        marker=0, target=1, verb=2, role="companion")
    add("benefactive-adjunct", "VP", "PREP_BENEF NP VP", "event_adjunct", "adverbial",
        "受益者可以区别于转移事件的接受对象。", "小明替小李买书", "小明替杯子买书",
        marker=0, target=1, verb=2, role="beneficiary")
    add("domain-adjunct", "S", "PREP_ABOUT NP SEP S", "discourse_topic", "information",
        "关于引入讨论域，不能替换内部事件论元。", "关于书，小明打开盒子", "关于打开，小明打开盒子",
        topic=1, content=3)
    add("topic-explicit", "S", "TOPIC NP SEP S", "discourse_topic", "information",
        "至于短语表示话题转换，保留后句原角色。", "至于书，小明打开盒子", "至于打开，小明打开盒子",
        topic=1, content=3)
    add("lexical-q-cleft", "S", "NP IS S DE", "cleft_focus", "information",
        "是……的将先行成分聚焦，内容保持为有结构的命题。", "小明是小李送苹果的", "小明是拿的",
        focus=0, content=2, priority=-2)
    add("adverb-verb", "VP", "ADV VP", "event_adverb", "adverbial",
        "时态、频率和方式副词按类别保留作用域。", "小明已经吃苹果", "小明已经苹果")
    add("adverb-clause", "S", "ADV S", "event_adverb", "adverbial",
        "句首副词的作用范围包括已绑定主语命题。", "突然小明打开盒子", "突然小明盒子", priority=-1)
    add("adverbial-de", "VP", "ADV COMPL_DEV VP", "event_adverb", "adverbial",
        "地字明确把方式表达附着到事件。", "小明慢慢地打开盒子", "小明经常地苹果", adv=0, body=2)
    add("progressive-event", "VP", "PROG VP", "aspect_scope", "aspect",
        "正在的事件内部进程被显式标出。", "小明正在读书", "小明正在书", prefix=0, body=1)
    add("prospective-event", "VP", "FUT VP", "aspect_scope", "aspect",
        "未实现的即将事件保持前瞻算子。", "小明即将打开盒子", "小明即将盒子", prefix=0, body=1)
    add("ability-scope", "VP", "ABILITY VP", "aspect_scope", "scope",
        "具有某事件能力不将该事件标为已经发生。", "小明能够打开盒子", "小明能够盒子",
        prefix=0, body=1)
    add("preliminary-event", "S", "INITIAL S", "phase_scope", "temporal",
        "初始事件阶段与事件自身开始点分开表示。", "起初小明喜欢书", "起初小明书",
        marker=0, body=1, phase="INITIAL")
    add("final-event", "S", "FINAL S", "phase_scope", "temporal",
        "最后阶段给事件相对顺序边界。", "最后小明关上盒子", "最后小明盒子",
        marker=0, body=1, phase="FINAL")
    add("accomplished-state", "S", "S FINISH", "sentential_particle", "aspect",
        "句末的了可作为状态转变标记保留，不等同动词完成体。", "盒子很大了", "盒子了", proposition=0, particle=1,
        priority=-2)
    add("interaction-particle", "S", "S EMOTIVE", "sentential_particle", "pragmatic",
        "句末互动语气作用于整体语义。", "小明打开盒子啊", "小明啊", proposition=0, particle=1)
    add("limitative-particle", "S", "S FIN", "sentential_particle", "pragmatic",
        "而已限制命题的相关解释范围。", "小明买书而已", "小明而已", proposition=0, particle=1)
    add("bare-object-relative", "NP", "NP VT DE NP", "relative_object", "relative",
        "无体标记的关系从句令中心词填已知谓词的宾语槽。", "小明拿走的书", "小明跑的书",
        typed={0: person, 3: n}, output=n, actor=0, frame=1, head=3)
    add("negative-object-relative", "NP", "NP OP VT DE NP", "relative_object", "relative",
        "内嵌否定只作用于限制性关系从句。", "小明没拿走的书", "小明没出发的书",
        typed={0: person, 4: n}, output=n, actor=0, frame=2, head=4, operator=1)
    add("subject-relative", "NP", "VI DE NP", "relative_subject", "relative",
        "关系从句的零形施动者由中心词填充。", "走的小明", "走的苹果",
        typed={2: n}, output=n, frame=0, head=2)
    add("subject-relative-perfected", "NP", "VI ASPECT DE NP", "relative_subject", "relative",
        "非过渡动词的体貌属于修饰从句。", "走了的小明", "走了的书",
        typed={3: n}, output=n, frame=0, head=3, aspect=1)
    add("subject-relative-object", "NP", "VT NP DE NP", "relative_subject", "relative",
        "保留显式宾语，中心词填主语空位而非和宾语竞争。", "打开盒子的小明", "打开盒子的苹果",
        typed={3: n}, output=n, frame=0, head=3, obj=1)
    add("subject-relative-object-aspect", "NP", "VT ASPECT NP DE NP", "relative_subject", "relative",
        "体标记先绑定关系从句，再将中心词注入主语。", "打开了盒子的小明", "打开了盒子的苹果",
        typed={4: n}, output=n, frame=0, head=4, obj=2, aspect=1)
    add("degree-complement", "VP", "VP DEG_DE DEG ADJ", "de_assessment", "complement",
        "得字补语度量发生方式，保留原事件角色。", "小明走得很快", "小明走得很盒子",
        event=0, degree=2, adjective=3)
    add("degree-complement-bare", "VP", "VP DEG_DE ADJ", "de_assessment", "complement",
        "无明确程度副词仍能表达事件方式评价。", "小明走得快", "小明走得苹果",
        event=0, degree=None, adjective=2)
    add("comparative-not-as", "S", "NP SUBEQ NP ADJ", "degree_comparison", "comparison",
        "不及把前项的属性度量排在后一项以下。", "盒子不如杯子大", "盒子不如杯子红",
        left=0, right=2, adjective=3, mode="LESS_THAN")
    add("comparative-explicit-differential", "S", "NP BI NP ADJ DELTA", "degree_comparison", "comparison",
        "比字比较保存差值类别。", "盒子比杯子大得多", "盒子比杯子红得多",
        left=0, right=2, adjective=3, mode="GREATER_THAN", degree=4)
    add("comparative-equality", "S", "NP PREP_WITH NP EQ ADJ", "degree_comparison", "comparison",
        "一样构式比较同一属性维度上的相等。", "盒子跟杯子一样大", "盒子跟杯子一样红",
        left=0, right=2, adjective=4, mode="EQUAL_DEGREE")
    add("comparison-difference", "S", "NP PREP_WITH NP DIFF", "distinct_entities", "comparison",
        "无给定性质时只断言二者有区别，保持区别维度未定。", "盒子跟杯子不同", "盒子跟盒子不同")
    add("exclusive-focus-argument", "S", "FOCUS_ONLY NP VP", "focus_proposition", "information",
        "只有一个主体进入限制性命题的候选范围。", "只小明打开盒子", "只小明盒子",
        marker=0, focus=1, body=2)
    add("exclusive-focus-predicate", "VP", "FOCUS_ONLY VP", "focus_proposition", "information",
        "只限制所陈述的事件，将焦点绑定于谓语。", "小明只打开盒子", "小明只盒子", marker=0, body=1)
    add("scalar-focus-clause", "S", "FOCUS_EVEN S", "focus_proposition", "information",
        "甚至为已完整的命题提供递进焦点。", "甚至小明打开盒子", "甚至小明盒子", marker=0, body=1)
    add("distributive-focus-group", "S", "NP FOCUS_ALL VP", "distributed_predication", "quantity",
        "都把事件绑定到显式并列或量化主语的成员域。", "小明和小李都打开盒子", "小明都打开盒子",
        actor=0, marker=1, body=2, priority=2)
    add("alternative-question", "S", "S OPT S", "alternative_question", "interrogative",
        "还是将两个完整命题包装成选择疑问的备选。", "小明打开盒子还是小李拿走书", "小明打开盒子还是小明打开盒子",
        left=0, right=2)
    add("polar-copula", "S", "NP IS NP OPT NP", "alternative_classification", "interrogative",
        "是不是名词分类通过两个独立补语构成可选判断。", "小明是学生还是老师", "小明是学生还是学生",
        subject=0, left=2, right=4)
    add("attitude-with-negation", "S", "NP OP ATT S", "factive_negation", "scope",
        "否定修饰态度持有者的谓词，嵌套命题不转为反向事实。", "小明不知道小李拿走书", "小明不书小李拿走书",
        subject=0, marker=1, attitude=2, complement=3)
    add("unless-condition", "S", "UNLESS S SEP ELSE S", "conditional_requirement", "condition",
        "除非给出例外条件，否则成立的是另一个命题。", "除非小明打开盒子，否则小李拿走书", "除非小明打开盒子，盒子",
        antecedent=1, consequent=4, mode="UNLESS")
    add("necessary-condition", "S", "NP NEC_IF VP SEP NEC_THEN VP", "conditional_requirement", "condition",
        "必要条件前的显式主体控制两个事件中的主语。", "小明只有打开盒子，才能拿走书", "小明只有打开盒子，所以能拿走书",
        antecedent=2, consequent=5, mode="NECESSARY_CONDITION", left_marker=1, right_marker=4, actor=0)
    add("necessary-condition-infix", "S", "NEC_IF S SEP NP NEC_THEN VP", "conditional_infix", "condition",
        "将才字位置前的主体只绑定到后件。", "只有小明打开盒子，小李才拿走书", "只有小明打开盒子，小李才书",
        antecedent=1, actor=3, vp=5, mode="NECESSARY_CONDITION")
    add("sufficient-condition", "S", "NP SUF_IF VP SEP SUF_THEN VP", "conditional_requirement", "condition",
        "充分条件前的显式主体控制两个事件中的主语。", "小明只要打开盒子，就能拿走书", "小明只要打开盒子，才能拿走书",
        antecedent=2, consequent=5, mode="SUFFICIENT_CONDITION", left_marker=1, right_marker=4, actor=0)
    add("sufficient-condition-infix", "S", "SUF_IF S SEP NP SUF_THEN VP", "conditional_infix", "condition",
        "只要和就分别引入前件和主体显化的后件。", "只要小明打开盒子，小李就拿走书", "只要小明打开盒子，小李就书",
        antecedent=1, actor=3, vp=5, mode="SUFFICIENT_CONDITION")
    add("otherwise-dependent", "S", "S SEP ELSE S", "coordination_event", "condition",
        "否则引入取决于前命题失败的后件。", "小明打开盒子，否则小李拿走书", "小明打开盒子，否则小李书",
        left=0, right=3, relation="OTHERWISE")
    add("before-event", "S", "S BEFORE_EVENT SEP S", "temporal_order", "temporal",
        "参考事件提供之前区间。", "小明打开盒子之前，小李拿走书", "小明盒子之前，小李拿走书",
        reference=0, matrix=3, mode="BEFORE", conjunct=1)
    add("after-event", "S", "S AFTER_EVENT SEP S", "temporal_order", "temporal",
        "参考事件提供之后区间。", "小明打开盒子以后，小李拿走书", "小明盒子以后，小李拿走书",
        reference=0, matrix=3, mode="AFTER", conjunct=1)
    add("since-event", "S", "BOUNDARY_FROM S SEP S", "temporal_order", "temporal",
        "自从指定后件时间区间的起始参考点。", "自从小明打开盒子，小李拿走书", "自从小明盒子，小李拿走书",
        reference=1, matrix=3, mode="SINCE", conjunct=0)
    add("until-event", "S", "S SEP BOUNDARY_UNTIL S", "temporal_order", "temporal",
        "直到指定持续事件的结束锚点。", "小明读书，直到小李拿走书", "小明书，直到小李拿走书",
        reference=3, matrix=0, mode="UNTIL", conjunct=2)
    add("simultaneous-events", "S", "S SEP PARALLEL S", "coordination_event", "coordination",
        "显式同时表示不同事件时间相交。", "小明打开盒子，同时小李拿走书", "小明打开盒子，同时小李书",
        left=0, right=3, relation="SIMULTANEOUS")
    add("parallel-shared-subject", "S", "NP PART1 VP PART1 VP", "coordination_event", "coordination",
        "单主体一边……一边共享主体并建立并发关系。", "小明一边读书一边喝水", "小明一边读书一边苹果",
        left=2, right=4, relation="PARALLEL_DURATIVE", actor=0)
    add("joint-shared-subject", "S", "NP BOTH1 VP BOTH2 VP", "coordination_event", "coordination",
        "既……又并列强调，避免推定先后。", "小明既读书又喝水", "小明既读书又苹果",
        left=2, right=4, relation="JOINT", actor=0)
    add("inclusive-branches", "S", "S OR S", "coordination_event", "coordination",
        "或者保留非排他的两个备选真值分支。", "小明打开盒子或者小李拿走书", "小明打开盒子或者小李书",
        left=0, right=2, relation="INCLUSIVE_DISJUNCTION")
    add("exclusive-branches", "S", "EITHER1 S SEP EITHER2 S", "coordination_event", "coordination",
        "要么……要么给出互斥的两个计划或命题。", "要么小明打开盒子，要么小李拿走书", "要么小明打开盒子，要么小李书",
        left=1, right=4, relation="EXCLUSIVE_DISJUNCTION")
    add("explanatory-restatement", "S", "S SEP EXPLANATION S", "explanatory_marker", "discourse",
        "后一命题详细说明前句，保留两句独立真值条件。", "小明打开盒子，也就是说小明拿走书",
        "小明打开盒子，也就是说小明书", a=0, marker=2, b=3)
    add("adversative-explanation", "S", "S SEP HOWEVER S", "explanatory_marker", "discourse",
        "显式转折可区分并列对照和违背预期。", "小明喜欢书，反而小李拿走书", "小明喜欢书，然而小李书",
        a=0, marker=2, b=3)
    add("correction-full", "S", "RESTATE SEP S", "correction_assertion", "dialogue",
        "接受带完整事件的复述候选并保留更正标记。", "更正，小明打开盒子", "更正，小明盒子",
        correction=0, content=2)
    add("correction-proposition", "S", "RESTATE SEP IS S", "correction_assertion", "dialogue",
        "是引导的更正命题仍在本轮明确绑定参与者。", "不对，是小明打开盒子", "不对，是小明盒子",
        correction=0, content=3)

    add("calendar-year", "YEAR", "CALNUM DATE_Y", "calendar_component", "temporal",
        "年数提供绝对公历年锚点。", "2024年小明打开盒子", "0000年小明打开盒子", field="year")
    add("calendar-month", "MONTH", "CALNUM DATE_M", "calendar_component", "temporal",
        "月数需要在 1 到 12 之间，仍可缺年度。", "9月小明打开盒子", "13月小明打开盒子", field="month")
    add("calendar-day", "DAY", "CALNUM DATE_D", "calendar_component", "temporal",
        "日数必须在合法范围并参与日期组装。", "9月25日小明打开盒子", "9月32日小明打开盒子", field="day")
    add("calendar-year-month", "YEARMONTH", "YEAR MONTH", "calendar_join", "temporal",
        "年月组合缩窄时间精度但不给定日期。", "2024年9月小明打开盒子", "2024年13月小明打开盒子",
        precision="month")
    add("calendar-month-day", "MONTHDAY", "MONTH DAY", "calendar_join", "temporal",
        "月日组合核对月与日而允许缺年度。", "2月29日小明打开盒子", "2月30日小明打开盒子",
        precision="day_without_year")
    add("calendar-full", "FULLDATE", "YEAR MONTH DAY", "calendar_join", "temporal",
        "完整日期检验年度闰日和其他公历边界。", "2024年2月29日小明打开盒子", "2023年2月29日小明打开盒子",
        precision="day")
    add("dated-year-clause", "S", "YEAR S", "calendar_scope", "temporal",
        "年级时间锚作用于全句。", "2024年小明打开盒子", "2024年小明盒子", anchor=0, body=1)
    add("dated-month-clause", "S", "MONTH S", "calendar_scope", "temporal",
        "月份时间锚保持年度未定。", "9月小明打开盒子", "9月苹果", anchor=0, body=1)
    add("dated-monthday-clause", "S", "MONTHDAY S", "calendar_scope", "temporal",
        "带月日的句子保存可能不完整的公历时间。", "2月29日小明打开盒子", "2月30日小明打开盒子",
        anchor=0, body=1)
    add("dated-yearmonth-clause", "S", "YEARMONTH S", "calendar_scope", "temporal",
        "年月日历输入限定为当月粗粒度时段。", "2024年9月小明打开盒子", "2024年13月小明打开盒子",
        anchor=0, body=1)
    add("dated-full-clause", "S", "FULLDATE S", "calendar_scope", "temporal",
        "前置完整日期提供事件的明确日历日期。", "2024年2月29日小明打开盒子", "2023年2月29日小明打开盒子",
        anchor=0, body=1)
    add("dated-full-vp", "VP", "DATE_CUE FULLDATE VP", "calendar_scope", "temporal",
        "于/在介词组将完整日期附着在谓语内部。", "小明于2024年2月29日打开盒子",
        "小明于2024年2月30日打开盒子", anchor=1, body=2, cue=0)
    add("dated-boundary", "S", "YEAR DATE_POST S", "calendar_scope", "temporal",
        "时间锚点后的方位时间词约束绝对年度边界。", "2024年以来小明打开盒子", "2024年以来小明盒子",
        anchor=0, body=2, cue=1)
    add("duration-quantity", "DURATION", "CALNUM DUR_UNIT", "value_duration", "temporal",
        "历时由正数和时间单位计算。", "小明读书三天", "小明读书零天")
    add("duration-event", "VP", "VP DURATION", "duration_scope", "temporal",
        "历时附着于未被完成体封闭的事件。", "小明读书三天", "小明读了书三天", event=0, duration=1)
    add("measurement-quantity", "MEAS", "CALNUM UNITS", "quantity_measure", "quantity",
        "计量实体提供正数和明确物理单位。", "桌子长三米", "桌子长零米")
    add("measurement-scalar", "S", "NP MEASURE MEAS", "scalar_measurement", "quantity",
        "标度词决定单位许可域与维度。", "桌子长三米", "桌子长三克", entity=0, marker=1, measurement=2)
    add("role-transition", "S", "NP CHANGE NP", "role_change", "copula",
        "成为反映角色状态变化及新的类描述。", "小明成为老师", "盒子成为老师", actor=0, operator=1, descriptor=2)
    add("institutional-position", "S", "NP SERVES NP", "role_change", "copula",
        "担任标明承担角色，不作实体等同。", "小明担任老师", "盒子担任老师", actor=0, operator=1, descriptor=2)
    add("delegated-agent", "S", "NP AGENT_PREP NP VT", "event", "voice",
        "由引入施动者，首项仍是被作用的主题。", "信由小明写", "信由书写", obj=0, subject=2, predicate=3)
    add("delegated-agent-aspect", "S", "NP AGENT_PREP NP VT ASPECT", "event", "voice",
        "由字施动者和受事在完成体下保持角色。", "信由小明写了", "信由书写了",
        obj=0, subject=2, predicate=3, asp=4, priority=1)
    add("recipient-final-aspect", "S", "NP BEI NP VD NP ASPECT", "event", "voice",
        "被动转移中句末体标记不占用接受者槽。", "书被小明还给小李了", "书被小明还给盒子了",
        obj=0, subject=2, predicate=3, extra=4, asp=5, priority=1)
    add("object-priority-transfer", "VP", "BA NP VD NP ASPECT", "event", "voice",
        "把字转移中的最后体标记作用于完整转移事件。", "小明把书递给小李了", "小明把书递给盒子了",
        obj=1, predicate=2, extra=3, asp=4, priority=1)
    add("placement-at-explicit", "VP", "VL NP AT NP", "give_location", "spatial",
        "把后置在字作为位置界标，确保同一位置只绑定一次。", "小明放书在桌子上", "小明放书在小李",
        pred=0, theme=1, location=3, typed={3: location})
    add("placement-ba-explicit", "VP", "BA NP VL AT NP", "give_location", "spatial",
        "把字处置的在字结果位置绑定到独立槽。", "小明把书放在桌子上", "小明把书放在小李",
        pred=2, theme=1, location=4, typed={4: location}, priority=2)
    add("resemblance", "S", "NP RESEMBLE NP", "resemblance", "comparison",
        "像提供比较对象，未指定具体量纲和数值。", "盒子像杯子", "盒子像盒子")
    add("potential-result-positive", "VP", "VT POT_YES POT_RESULT NP", "potential_complement", "complement",
        "得字可能补语表达有能力达成一种结果。", "小明拿得到书", "小明喜欢得到书",
        verb=0, polarity=1, marker=2, target=3)
    add("potential-result-negative", "VP", "VT POT_NO POT_RESULT NP", "potential_complement", "complement",
        "不字可能补语阻断结果的可达性。", "小明拿不到书", "小明喜欢不到书",
        verb=0, polarity=1, marker=2, target=3)
    add("completive-participle", "VP", "VT RESULT NP", "content_completion", "complement",
        "完字态度显化完成结果而不擅自标记完成体。", "小明写完信", "小明喜欢完信",
        predicate=0, obj=2, comp=1)
    add("object-disposal-completion", "VP", "BA NP VT RESULT", "content_completion", "complement",
        "把字的预置对象由完表示有界事件结果。", "小明把信写完", "小明把信喜欢完",
        predicate=2, obj=1, comp=3, priority=1)
    add("agent-suppressed-completion", "S", "NP BEI VT RESULT", "content_completion", "complement",
        "被字缺施动者时只断言主题的完成结果，不引入人物。", "信被写完", "信被喜欢完",
        predicate=2, obj=0, comp=3, suppress=True)
    add("descriptive-gap", "NP", "DEG ADJ DE", "nominalize_property", "relative",
        "程度属性转作名词性描述，保留其所指未知。", "很红的", "很打开的", output={"entity_type": "thing"})
    add("speech-as-correction", "S", "NEG_ALT S SEP POS_ALT S", "negated_alternative", "discourse",
        "不是……而是为两种读取赋不同极性。", "不是小明打开盒子，而是小李打开盒子",
        "不是小明打开盒子，而是小明打开盒子", left=1, right=4)
    add("final-durative", "S", "S FINAL_EST", "sentential_particle", "pragmatic",
        "句尾着呢强调当前状态延续。", "盒子很大着呢", "小明着呢", proposition=0, particle=1)

    return original + new


def inherited_slots(operation, params):
    compared = {"AT": {2: ("location", "Location")}, "EXISTS": {0: ("location", "Location")},
                "COMPARE": {0: ("$comparison_type", "Subject"), 2: ("$comparison_type", "Standard")}}
    options = {
        "quantity": {2: ("$head_type", "Head")}, "modify": {params.get("nominal"): ("$head_type", "Head")},
        "relative": {0: ("person", "EmbeddedSubject"), 4: ("$head_type", "Head")},
        "join": {0: ("$head_type", "CoordHead"), 2: ("$head_type", "CoordTail")},
        "nominal_location": {0: ("$head_type", "Head"), 2: ("location", "Location")},
        "attitude": {0: ("person", "Holder")}, "pivotal": {0: ("person", "Requester"), 2: ("person", "Addressee")},
        "serial": {1: ("location", "Destination")}, "motion": {1: ("location", "Destination")},
    }
    return compared[params["relation"]] if operation == "relation" else options.get(operation, {})


def compile_grammar(chart, entries, defs=None, invoke=None):
    """Compile each reviewed contract to a behavior-bearing GE03 Grammar Class."""
    defs = defs if defs is not None else SemanticDefs(chart.Reject)
    rules = []
    for entry in entries:
        operation, params, lhs = getattr(defs, entry["operation"]), entry["params"], entry["lhs"]

        def compose(children, operation=operation, params=params, lhs=lhs, ref=entry["def_id"]):
            values = tuple(child.data for child in children)
            result = invoke(ref, operation, values, params) if invoke else operation(values, **params)
            return chart.Value(lhs, result)

        typed = entry.get("typed", {})
        output = entry.get("output", {})
        inherited = inherited_slots(entry["operation"], params) if entry["origin"] == "SF01" else {}
        if entry["origin"] == "SF01" and lhs == "NP":
            output = {"entity_type": "$head_type"}
        slots = []
        for index, category in enumerate(entry["slots"]):
            constraints = typed.get(index, typed.get(str(index), {}))
            if index in inherited:
                expected, role = inherited[index]
                slots.append(chart.Slot(category, (("entity_type", expected),), role))
            elif constraints:
                slots.append(chart.Slot(category, tuple(constraints.items()), "Daughter" + str(index + 1)))
            else:
                slots.append(chart.Slot(category))
        rules.append(chart.Rule(entry["grammar_id"], lhs, tuple(slots), compose,
                                priority=entry["priority"], source=tuple(entry["evidence_ids"]),
                                output_features=tuple(output.items()), scope="research-dialogue",
                                effects=tuple(entry["effects"]), examples=tuple(entry.get("examples", ()))))
    return chart.compile_rules(rules)

