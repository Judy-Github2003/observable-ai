"""Typed surface and lexical classes for the SF01 research cohort. Codex, 2026-12-01."""

from dataclasses import dataclass
from itertools import groupby

PROFILE = "zh-Hans-Mandarin-Modern"
DEFAULT_PEOPLE = (
    "小王", "小李", "小明", "小红", "小陈", "小张", "小赵", "小林", "小周", "小刘",
    "小雨", "小雪", "小青", "张三", "李四", "王五", "李雷", "韩梅梅",
    "阿明", "阿兰", "阿杰", "老师", "学生", "孩子", "妈妈", "爸爸", "姐姐",
)
THINGS = {
    "书": "book", "书本": "book", "教材": "book", "小说": "book", "词典": "book",
    "笔": "rod", "铅笔": "rod", "钢笔": "rod", "筷子": "rod", "雨伞": "rod",
    "纸": "sheet", "照片": "sheet", "卡片": "sheet", "票": "sheet",
    "盒子": "container", "盒": "container", "木匣": "container", "箱子": "container",
    "杯子": "container", "水杯": "container", "碗": "container", "瓶子": "container",
    "书包": "container", "袋子": "container", "篮子": "container", "柜子": "container",
    "桌子": "furniture", "桌": "furniture", "椅子": "furniture", "门": "thing",
    "窗户": "thing", "画": "thing", "礼物": "thing", "钥匙": "thing", "石头": "thing",
    "苹果": "fruit", "香蕉": "fruit", "梨": "fruit", "桃子": "fruit", "橘子": "fruit",
    "猫": "animal", "狗": "animal", "鸟": "animal", "鱼": "animal", "小猫": "animal",
    "水": "liquid", "茶": "liquid", "牛奶": "liquid", "灯": "thing", "灯光": "thing",
    "纸鹤": "thing", "鹤": "animal", "作业": "thing", "报告": "thing", "包裹": "thing",
    "书籍": "book", "地图": "sheet", "文件": "thing", "笔记本": "book", "球": "thing",
    "面包": "thing", "盘子": "container", "信": "thing", "信件": "thing", "手机": "thing",
    "花瓶": "container", "花": "thing", "海报": "sheet",
}
PLACES = {
    "桌上", "桌子上", "桌面", "桌边", "桌下", "桌子下", "桌子旁", "门口", "门外", "屋里",
    "盒里", "盒子里", "盒内", "木匣里", "箱子里", "箱里", "柜子里", "柜里", "书包里",
    "包里", "家里", "学校", "教室", "图书馆", "公园", "办公室", "书店", "椅子上", "窗边",
    "柜子上", "架子上", "书架上", "篮子里", "门旁", "阳台", "客厅", "厨房",
}
ADJECTIVES = {
    "红": ("COLOR", "red"), "红色": ("COLOR", "red"),
    "绿": ("COLOR", "green"), "绿色": ("COLOR", "green"),
    "蓝": ("COLOR", "blue"), "蓝色": ("COLOR", "blue"),
    "白": ("COLOR", "white"), "黄色": ("COLOR", "yellow"),
    "大": ("SIZE", "big"), "小": ("SIZE", "small"), "高": ("HEIGHT", "high"),
    "矮": ("HEIGHT", "low"), "长": ("LENGTH", "long"), "短": ("LENGTH", "short"),
    "重": ("WEIGHT", "heavy"), "轻": ("WEIGHT", "light"), "新": ("AGE", "new"), "旧": ("AGE", "old"),
    "漂亮": ("LOOK", "pretty"), "干净": ("CLEANLINESS", "clean"), "快": ("SPEED", "fast"),
}
CLASSIFIERS = {
    "本": ("book",), "支": ("rod",), "张": ("sheet",), "只": ("animal",),
    "个": ("thing", "person", "container", "fruit", "furniture"), "把": ("rod",),
    "杯": ("liquid",), "条": ("animal", "rod"), "件": ("thing",), "封": ("thing",),
}
NUMBERS = dict(zip("一二三四五六七八九十", range(1, 11))) | {"两": 2}
PREFIX = {
    "不": "NEGATION", "没": "NEGATION", "没有": "NEGATION", "未": "NEGATION",
    "可能": "POSSIBILITY", "也许": "POSSIBILITY", "或许": "POSSIBILITY",
    "应该": "OBLIGATION", "需要": "OBLIGATION", "必须": "NECESSITY",
}
ATTITUDES = {"知道": "PRESUPPOSED", "发现": "PRESUPPOSED", "以为": "UNCOMMITTED",
             "认为": "UNCOMMITTED", "听说": "UNCOMMITTED", "声称": "UNCOMMITTED", "觉得": "UNCOMMITTED",
             "说": "UNCOMMITTED", "怀疑": "UNCOMMITTED"}
MARKERS = {
    "把": "BA", "被": "BEI", "的": "DE", "在": "AT", "有": "HAVE", "比": "BI",
    "和": "AND", "与": "AND", "去": "GO", "来": "GO",
    "请": "PIV", "让": "PIV", "叫": "PIV",
    "如果": "IF", "若": "IF", "假如": "IF", "就": "THEN", "那么": "THEN",
    "因为": "BECAUSE", "由于": "BECAUSE", "所以": "THUS", "因此": "THUS",
    "虽然": "ALTHOUGH", "尽管": "ALTHOUGH", "但是": "BUT", "但": "BUT", "可是": "BUT",
    "然后": "AFTER", "接着": "AFTER", "而且": "AFTER",
    "先": "FIRST", "再": "AFTER",
    "不对": "REPAIR", "更正为": "REPAIR", "更正": "REPAIR", "应该是": "REPAIR",
    "是": "IS", "不是": "NOTIS", "而是": "IS", "是指": "IS",
    "，": "SEP", ",": "SEP", "；": "SEP", ";": "SEP",
    "了": "ASPECT", "过": "ASPECT", "着": "ASPECT",
    "“": "QOPEN", "”": "QCLOSE", "「": "QOPEN", "」": "QCLOSE", "：": "COLON", ":": "COLON",
    "。": "STOP", "？": "STOP", "！": "STOP", "?": "STOP", "!": "STOP",
    "为了": "PURPOSE", "以便": "PURPOSE", "要是": "IF", "才": "THEN",
    "谁": "WH", "什么": "WH", "哪里": "WH", "哪儿": "WH",
    "昨天": "TIME", "今天": "TIME", "明天": "TIME", "刚才": "TIME",
    "完": "RESULT", "干净": "RESULT", "起来": "RESULT", "下来": "RESULT",
}
ASPECTS = {"了": "PERFECTIVE", "过": "EXPERIENTIAL", "着": "DURATIVE"}
TEACHER_EVIDENCE = "OA:SF01:TEACHER:lexical"


@dataclass(frozen=True, slots=True)
class FrameClass:
    spelling: str
    category: str
    predicate: str
    subject_role: str
    object_role: str
    extra_role: str | None = None

    def value(self, start):
        return {"spelling": self.spelling, "predicate": self.predicate,
                "subject_role": self.subject_role, "object_role": self.object_role,
                "extra_role": self.extra_role, "span": [start, start + len(self.spelling)],
                "class_id": "OA:SF01:VALENCY:" + self.predicate,
                "evidence_ids": [TEACHER_EVIDENCE]}


def frames():
    for words, canonical, subject, extra in (
        (("给",), "给", "giver", "recipient"),
        (("递给",), "递给", "giver", "recipient"),
        (("交给",), "交给", "giver", "recipient"),
        (("借给",), "借给", "lender", "borrower"),
        (("还给",), "还给", "returner", "recipient"),
        (("送给",), "送给", "giver", "recipient"),
        (("寄给",), "寄给", "giver", "recipient"),
    ):
        for text in words:
            yield FrameClass(text, "VD", canonical, subject, "theme", extra)
    for text in ("放", "放在", "放到", "放进"):
        yield FrameClass(text, "VL", "放在", "mover", "theme", "location")
    table = {
        "归还": ("returner", "theme"), "打开": ("actor", "theme"), "关上": ("actor", "theme"),
        "关掉": ("actor", "theme"), "拿走": ("actor", "theme"), "带走": ("actor", "theme"),
        "拿": ("actor", "theme"), "拿起": ("actor", "theme"), "收起": ("actor", "theme"),
        "喜欢": ("experiencer", "stimulus"), "收到": ("recipient", "theme"),
        "接到": ("recipient", "theme"), "看见": ("experiencer", "theme"), "看": ("experiencer", "theme"),
        "读": ("reader", "theme"), "阅读": ("reader", "theme"),
        "写": ("writer", "theme"), "买": ("buyer", "theme"),
        "捡起": ("actor", "theme"), "洗": ("actor", "theme"), "喝": ("actor", "theme"),
        "擦": ("actor", "theme"), "吃": ("actor", "theme"), "找": ("actor", "theme"),
        "借": ("borrower", "theme"), "还": ("returner", "theme"), "送": ("giver", "theme"),
        "整理": ("actor", "theme"), "关闭": ("actor", "theme"),
        "推": ("actor", "theme"), "搬": ("mover", "theme"),
    }
    for text, (subject, obj) in table.items():
        yield FrameClass(text, "VT", text, subject, obj)
    for text in ("离开", "到达", "出发", "回去", "进来", "坐下", "来", "走", "跑", "回家"):
        yield FrameClass(text, "VI", text, "actor", "theme")


def nominal(surface, entity_type, entity_class, start, canonical=None):
    return {"kind": "nominal", "head": surface, "id": canonical or surface,
            "entity_type": entity_type, "entity_class": entity_class,
            "span": [start, start + len(surface)], "sense_id": "OA:SF01:CLASS:" + entity_class + ":" + surface,
            "modifiers": [], "quantity": None, "classifier": None,
            "evidence_ids": [TEACHER_EVIDENCE]}


class LexicalClasses:
    """Return a chart lattice; lexical competition is retained rather than rewritten."""

    def __init__(self, chart, entities=None):
        self.chart = chart
        self.people = {name: "person" for name in DEFAULT_PEOPLE}
        self.people.update(entities or {})
        if any(not word or kind not in {"person", "thing", "location"}
               for word, kind in self.people.items()):
            raise ValueError("declared entities require a name and an allowed type")
        self.frame_index = {}
        for frame in frames():
            self.frame_index.setdefault(frame.spelling[0], []).append(frame)
        words = set(self.people) | set(THINGS) | set(PLACES) | set(ADJECTIVES) | set(CLASSIFIERS)
        words |= set(MARKERS) | set(PREFIX) | set(ATTITUDES) | set(NUMBERS) | {"他", "她", "它", "他们", "她们", "它们"}
        self.index = {head: tuple(group) for head, group in groupby(sorted(words), key=lambda word: word[0])}

    def lattice(self, text):
        def edge(i, word, category, body, **metadata):
            return self.chart.Edge(i, i + len(word), category, self.chart.Value(category, body),
                                   lexeme_id=metadata.pop("lexeme_id", f"OA:SF01:LEX:{word}:{category}"),
                                   features=(("entity_type", body["entity_type"]),) if category == "NP" else (),
                                   **metadata)

        for i, char in enumerate(text):
            for word in self.index.get(char, ()):
                if not text.startswith(word, i):
                    continue
                if word in self.people:
                    kind = self.people[word]
                    value = {**nominal(word, kind, kind, i), "sense_id": f"OA:SF01:ENTITY:{word}"}
                    yield edge(i, word, "NP", value, sense_id=value["sense_id"])
                if word in THINGS:
                    value = nominal(word, "thing", THINGS[word], i)
                    yield edge(i, word, "NP", value, sense_id=value["sense_id"])
                    if word == "苹果":
                        other = nominal(word, "organization", "brand", i)
                        yield edge(i, word, "NP", other, sense_id=other["sense_id"])
                if word in PLACES:
                    value = nominal(word, "location", "location", i)
                    yield edge(i, word, "NP", value, sense_id=value["sense_id"])
                if word in {"他", "她", "它", "他们", "她们", "它们"}:
                    kind = "thing" if word[0] == "它" else "person"
                    value = {**nominal(word, kind, "pronoun", i), "id": None,
                             "reference": "pronoun", "plural": len(word) == 2}
                    yield edge(i, word, "NP", value, sense_id=value["sense_id"])
                if word in ADJECTIVES:
                    prop, name = ADJECTIVES[word]
                    yield edge(i, word, "ADJ", {"surface": word, "feature": prop, "value": name,
                                                  "span": [i, i + len(word)]})
                if word in CLASSIFIERS:
                    yield edge(i, word, "CL", {"surface": word, "allowed": CLASSIFIERS[word]})
                if word in NUMBERS:
                    yield edge(i, word, "NUM", {"surface": word, "value": NUMBERS[word]})
                if word in MARKERS:
                    category = MARKERS[word]
                    yield edge(i, word, category, {"surface": word, "span": [i, i + len(word)],
                                                  "aspect": ASPECTS.get(word)})
                if word in PREFIX:
                    yield edge(i, word, "OP", {"surface": word, "operator": PREFIX[word],
                                              "span": [i, i + len(word)]})
                if word in ATTITUDES:
                    yield edge(i, word, "ATT", {"predicate": word, "factivity": ATTITUDES[word],
                                               "span": [i, i + len(word)]})
            for frame in self.frame_index.get(char, ()):
                if text.startswith(frame.spelling, i):
                    yield edge(i, frame.spelling, frame.category, frame.value(i),
                               predicate_id=f"OA:SF01:VALENCY:{frame.predicate}")