"""Codex, 2026-12-03. Compositional chart over declared Mandarin word occurrences."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256
from itertools import product
import json


VERSION = "stcn01-grammar-1"
MARKER = {
    "的": ("DE",), "地": ("DE_ADV",), "得": ("DE_COMP",),
    "将": ("BA", "AUX"), "被": ("BEI",), "由": ("PREP",),
    "从": ("PREP",), "向": ("PREP",), "给": ("PREP",), "到": ("PREP",),
    "在": ("PREP", "V"), "用": ("PREP", "V"), "于": ("PREP",),
    "里": ("LOC",), "里面": ("LOC",), "内": ("LOC",), "中": ("LOC",),
    "上": ("LOC",), "下": ("LOC",), "旁": ("LOC",), "前": ("LOC",), "后": ("LOC",),
    "上方": ("LOC",), "下方": ("LOC",), "旁边": ("LOC",), "附近": ("LOC",),
    "了": ("ASP",), "过": ("ASP",), "着": ("ASP",),
    "不": ("NEG",), "没有": ("NEG",), "没": ("NEG",), "未": ("NEG",), "并未": ("NEG",),
    "可能": ("AUX",), "应该": ("AUX",), "已经": ("ADV",), "正在": ("ADV",),
    "昨天": ("ADV",), "今天": ("ADV",), "明天": ("ADV",), "前天": ("ADV",),
    "后天": ("ADV",), "刚才": ("ADV",), "刚刚": ("ADV",),
    "和": ("JOIN",), "与": ("JOIN",), "及": ("JOIN",), "或者": ("JOIN",),
    "并且": ("JOIN",), "而且": ("JOIN",), "但": ("JOIN",), "但是": ("JOIN",),
    "随后": ("JOIN", "ADV"), "然后": ("JOIN", "ADV"),
    "如果": ("IF",), "若": ("IF",), "假如": ("IF",),
    "那么": ("THEN",), "则": ("THEN",),
    "，": ("COMMA",), ",": ("COMMA",), "；": ("COMMA",), ";": ("COMMA",),
    "。": ("END",), "！": ("END",), "？": ("END",), "!": ("END",), "?": ("END",),
    "吗": ("Q",), "么": ("Q",), "呢": ("Q",), "哪里": ("N", "QWORD"),
    "哪儿": ("N", "QWORD"), "什么": ("N", "QWORD"), "谁": ("N", "QWORD"),
    "这": ("DET",), "那": ("DET",), "每": ("DET",), "另": ("DET",), "其中": ("DET",),
    "个": ("CLF",), "本": ("CLF",), "张": ("CLF",), "件": ("CLF",), "位": ("CLF",),
    "名": ("CLF",), "只": ("CLF", "ADV"), "条": ("CLF",), "台": ("CLF",),
    "支": ("CLF",), "份": ("CLF",), "辆": ("CLF",), "杯": ("CLF",),
    "块": ("CLF",), "箱": ("CLF",), "把": ("BA", "CLF"),
    "开": ("RESULT", "V"), "完": ("RESULT", "V"), "好": ("RESULT", "AP"),
}
# A closed inventory of structural cues. Content-word roles always require the lexicon/solver.
_MARKER_POS = {
    "DE": {"PART", "SCONJ"}, "DE_ADV": {"PART"}, "DE_COMP": {"PART"},
    "BA": {"ADP", "PART", "AUX"}, "BEI": {"ADP", "PART", "AUX"},
    "PREP": {"ADP", "VERB"}, "LOC": {"ADP", "NOUN", "PART"},
    "ASP": {"PART", "AUX", "VERB"}, "NEG": {"ADV", "PART", "AUX"},
    "AUX": {"AUX", "ADV", "VERB"}, "ADV": {"ADV"}, "RESULT": {"VERB", "ADJ", "PART"},
    "JOIN": {"CCONJ", "SCONJ", "ADV", "ADP"}, "IF": {"SCONJ", "ADP"},
    "THEN": {"SCONJ", "ADV"}, "Q": {"PART", "PRON"},
    "QWORD": {"PRON", "ADV", "DET"}, "CLF": {"NOUN", "NUM", "PART"},
    "DET": {"DET", "PRON", "ADV"}, "V": {"VERB", "AUX"}, "N": {"PRON", "NOUN"},
    "AP": {"ADJ"}, "COMMA": {"PUNCT"}, "END": {"PUNCT"},
}
POS_ALIAS = {
    "N": "NOUN", "NN": "NOUN", "NAME": "PROPN", "PN": "PROPN", "NR": "PROPN", "NT": "NOUN",
    "V": "VERB", "VV": "VERB", "VE": "VERB", "VC": "VERB", "A": "ADJ", "JJ": "ADJ",
    "AD": "ADV", "M": "NOUN", "CL": "NOUN", "CD": "NUM", "PU": "PUNCT",
}
POS_CATEGORY = {"NOUN": "N", "PROPN": "N", "PRON": "N", "VERB": "V", "AUX": "AUX",
                "ADJ": "AP", "ADV": "ADV", "NUM": "NUM", "DET": "DET", "ADP": "PREP",
                "CCONJ": "JOIN", "SCONJ": "JOIN"}
DIGITS = frozenset("零〇一二两三四五六七八九十百千万亿0123456789０１２３４５６７８９")
@dataclass(frozen=True)
class Rule:
    key: str
    result: str
    inputs: tuple[str, ...]
    head: int
    operation: str
    evidence: str
    positive_tests: tuple[str, ...]
    negative_tests: tuple[str, ...]


def rule(key, result, types, head, operation, positive, negative):
    return Rule("STCN01:" + key, result, tuple(types.split()), head, operation,
                "STCN01:Mandarin overt constituent contract", (positive,), (negative,))


RULES = (
    rule("noun", "NP", "N", 0, "identity", "茶杯", "仅连接词"),
    rule("verb", "VP", "V", 0, "predicate", "下降", "形容词当动作"),
    rule("adj-predicate", "VP", "AP", 0, "attribute-predicate", "天气寒冷", "属性无承载物"),
    rule("number-classifier", "QP", "NUM CLF", 0, "quantity", "三支", "量词无数字"),
    rule("quantified-np", "NP", "QP NP", 1, "quantifies", "三支新的铅笔", "量词类不相容"),
    rule("determined-np", "NP", "DET NP", 1, "determines", "这把椅子", "未知指代写状态"),
    rule("adjective-de", "AP_DE", "AP DE", 0, "modifier-marker", "绿色的", "的不是固定修饰义"),
    rule("adjective-np", "NP", "AP NP", 1, "modifies", "厚纸板", "角色不合类型"),
    rule("de-adjective-np", "NP", "AP_DE NP", 1, "modifies", "蓝色的书包", "未知头补类型"),
    rule("owner-de", "OWNER_DE", "NP DE", 0, "possessor-marker", "邻居的", "无所有成分"),
    rule("owned-np", "NP", "OWNER_DE NP", 1, "possesses", "邻居的钢笔", "复合中心缺失"),
    rule("locative-np", "NP", "NP LOC", 0, "localizes", "柜子里面", "位置无参照物"),
    rule("prep", "PP", "PREP NP", 1, "prepositional-object", "从柜子里", "介词无宾语"),
    rule("aspect", "VP", "VP ASP", 0, "aspect", "看了", "着各义不可通配"),
    rule("negation", "VP", "NEG VP", 1, "negates", "没有购买", "否定事实误写"),
    rule("modality", "VP", "AUX VP", 1, "modal", "可能会来", "可能误作肯定"),
    rule("adverb", "VP", "ADV VP", 1, "adverbial", "已经放回", "副词作施事"),
    rule("manner-de", "MANNER", "AP DE_ADV", 0, "manner-marker", "缓慢地", "的/地区分"),
    rule("manner", "VP", "MANNER VP", 1, "manner-adverbial", "缓慢地转动", "方式触发动作"),
    rule("before-predicate-pp", "VP", "PP VP", 1, "pre-verbal-pp", "从银行提取", "没有谓语"),
    rule("after-predicate-pp", "VP", "VP PP", 0, "post-verbal-pp", "放在桌上", "介词无对象"),
    rule("direct-object", "VP", "VP NP", 0, "object", "借了两本书", "无类型不等于有论元"),
    rule("clausal-object", "VP", "VP S", 0, "clausal-object", "确认老师到了", "嵌入语句误作断言"),
    rule("result-complement", "VP", "VP RESULT", 0, "resultative", "推开", "结果不等于新事件"),
    rule("complement-marker", "COMP_DE", "DE_COMP AP", 1, "complement-marker", "得很快", "的/地区分"),
    rule("degree-complement", "VP", "VP COMP_DE", 0, "degree-complement", "跑得快", "程度无谓语"),
    rule("subject", "S", "NP VP", 1, "subject", "图书馆有读者", "句法成功不是语义通过"),
    rule("disposal-front", "BA_NP", "BA NP", 1, "disposal-object", "把文件", "把无后续成分"),
    rule("disposal-vp", "VP", "BA_NP VP", 1, "disposal", "把文件送到柜台", "把字都配固定槽"),
    rule("passive-front", "BEI_NP", "BEI NP", 1, "passive-agent", "被小王", "被后无证据主体"),
    rule("passive-vp", "VP", "BEI_NP VP", 1, "passive", "被小王搬进仓库", "患者作为施事"),
    rule("short-passive", "VP", "BEI VP", 1, "short-passive", "被收回", "补出未知施事"),
    rule("np-conjunction", "NP_JOIN", "NP JOIN", 0, "coord-left", "钢笔和", "缺右词组"),
    rule("np-coordination", "NP", "NP_JOIN NP", 0, "coordinate-np", "钢笔和尺子", "异类型不能直接同化"),
    rule("vp-conjunction", "VP_JOIN", "VP JOIN", 0, "coord-left", "阅读并且", "缺下级谓语"),
    rule("vp-coordination", "VP", "VP_JOIN VP", 0, "coordinate-vp", "阅读并且书写", "不捏造共有论元"),
    rule("sentence-join", "S_JOIN", "S JOIN", 0, "coord-left", "老师到达然后", "缺分句"),
    rule("sentence-comma", "S_JOIN", "S COMMA", 0, "coord-left", "老师到达，", "仅逗号非因果"),
    rule("sentence-bridge", "S_JOIN", "S_JOIN JOIN", 0, "coord-marker", "老师到达，随后", "缺第二分句"),
    rule("sentence-coordination", "S", "S_JOIN S", 0, "coordinate-sentence", "老师来了，随后学生开始读书", "时序无标记不武断"),
    rule("if-clause", "IF_S", "IF S", 1, "condition", "如果小王到达", "只条件没有后件"),
    rule("if-intransitive", "IF_S", "IF VP", 1, "condition-no-overt-subject", "如果下雨", "不补出未知主体"),
    rule("if-comma", "IF_S", "IF_S COMMA", 0, "condition-separator", "如果下雨，", "不能独立肯定"),
    rule("if-then", "IF_S", "IF_S THEN", 0, "consequent-marker", "如果下雨，那么", "后件缺失"),
    rule("conditional", "S", "IF_S S", 1, "conditional", "如果下雨，那么小王就离开", "条件不是自然事实"),
    rule("question", "S", "S Q", 0, "question", "钥匙在桌上吗", "问题非肯定"),
    rule("ending", "ROOT", "S END", 0, "punctuation", "小王回来了。", "标点不能生成句法"),
    rule("phrase-ending", "ROOT", "NP END", 0, "punctuation", "小王的书包。", "片段无谓语不作断言"),
    rule("bare-vp-ending", "ROOT", "VP END", 0, "punctuation", "天亮了。", "省略未知施事"),
    rule("document", "ROOT", "ROOT ROOT", 0, "document", "小王进门。老师回头。", "跨段身份不能强行合并"),
)
UNARY = defaultdict(list)
BINARY = defaultdict(list)
for spec in RULES:
    (UNARY if len(spec.inputs) == 1 else BINARY)[spec.inputs].append(spec)


def registry():
    """Export the same rules that are called by the chart."""
    return [{"id": r.key, "version": VERSION, "source_refs": [r.evidence],
             "inputs": [{"category": cat, "optional": False} for cat in r.inputs],
             "head":r.head, "preconditions":["adjacent token spans", "declared constituent categories"],
             "output":r.result, "semantic_operations":[r.operation],
             "scope":"standard Mandarin overt structure", "dependencies":[],
             "cost":1, "positive_tests":list(r.positive_tests), "negative_tests":list(r.negative_tests)} for r in RULES]


def levels(token, verb_forms):
    text = token["text"]
    forced = token.get("pos")
    if forced:
        pos = {POS_ALIAS.get(forced, forced)}
    else:
        choices = {s["pos"] for s in token.get("senses", ()) if s.get("pos")}
        if not choices and token.get("best_pos"):
            choices.add(token["best_pos"])
        pos = {POS_ALIAS.get(p, p) for p in choices}
    matches = {cat: 1.0 for p, cat in POS_CATEGORY.items() if p in pos}
    for cat in MARKER.get(text, ()):
        if not forced or pos & _MARKER_POS.get(cat, set()):
            matches[cat] = 1.2
    if not forced and text in verb_forms:
        matches["V"] = 1.25
    if not forced and text and set(text) <= DIGITS:
        matches["NUM"] = 1.1
    if not matches and pos <= {"X",""}:
        # A syntactic unknown nominal is provisional. The semantic bridge still
        # requires evidence and the frozen resolver never treats it as a Class.
        matches["N"] = -.9
    return matches


_LINKS = {
    "subject": "nsubj", "object": "obj", "clausal-object": "ccomp",
    "quantifies": "nummod", "modifies": "amod", "determines": "det",
    "possesses": "nmod", "pre-verbal-pp": "obl", "post-verbal-pp": "obl",
    "negates": "advmod", "adverbial": "advmod", "manner-adverbial":"advmod",
    "coordinate-sentence": "conj", "coordinate-np": "conj", "coordinate-vp":"conj",
}


def _link_relation(spec):
    return _LINKS.get(spec.operation, spec.operation)


class Chart:
    def __init__(self, tokens, hints, max_nodes, width, work_limit):
        self.tokens = tokens
        self.max_nodes, self.width, self.work_limit = max_nodes, width, work_limit
        self.cells = defaultdict(lambda: defaultdict(list))
        self.nodes = {}
        self.attempts = 0
        self.dropped = Counter()
        self.hints = hints
        self.matched_hints = Counter()
        self.incompatible_hints = Counter()
        self.hint_heads = defaultdict(set)
        for head, dependent, relation in hints:
            base_relation = relation.split(":",1)[0]
            self.hint_heads[dependent,base_relation].add(head)

    def add(self, l, h, cat, key, operation, head, children, weight, pending=()):
        self.attempts += 1
        if self.attempts > self.work_limit:
            self.dropped["work_budget"] += 1
            return None
        bucket = self.cells[l,h][cat]
        if len(bucket) >= self.width:
            self.dropped["cell_width"] += 1
            return None
        if len(self.nodes) >= self.max_nodes:
            self.dropped["node_cap"] += 1
            return None
        sig = [l, h, cat, key, head, children]
        identity = sha256(json.dumps(sig, separators=(",", ":")).encode()).hexdigest()[:20]
        if identity in self.nodes:
            return None
        t = self.tokens
        node = {"id":identity, "category":cat, "rule":key, "operation":operation,
                "head": t[head]["id"], "head_index":head, "token_range":[l,h],
                "token_ids":[row["id"] for row in t[l:h]], "span":[t[l]["start"], t[h-1]["end"]],
                "children":list(children), "score":round(weight,6), "pending":sorted(set(pending)),
                "syntax_relation":_LINKS.get(operation)}
        self.nodes[identity] = node
        bucket.append(identity)
        return node

    def combine(self, l, h, spec, daughters):
        rows = [self.nodes[i] for i in daughters]
        head = rows[spec.head]
        weight = sum(n["score"] for n in rows) + .09
        # Avoid multiple particles, arbitrarily many nominal objects, and
        # assertions about every juxtaposed token sequence. Other candidates
        # with different spans stay distinct.
        if spec.operation == "object" and sum(
            x["operation"] == "object" for x in self.vp_chain(rows[0])
        ) >= 2:
            return None
        if spec.operation in {"aspect","resultative","clausal-object"} and any(
            x["operation"] == spec.operation for x in self.vp_chain(rows[0])
        ):
            return None
        if spec.operation == "post-verbal-pp" and rows[0]["operation"] == "clausal-object":
            return None
        relation = _link_relation(spec)
        for j, child in enumerate(rows):
            if j == spec.head:
                continue
            expected = self.hint_heads.get((child["head"],relation),set())
            if relation in {"nsubj","obj","ccomp","obl"} and expected and head["head"] not in expected:
                self.incompatible_hints[relation] += 1
                return None
            if head["head"] in expected:
                weight += 1.5
                self.matched_hints[relation] += 1
        pending = {p for n in rows for p in n["pending"]}
        return self.add(l,h,spec.result,spec.key,spec.operation,head["head_index"],daughters,weight,pending)

    def vp_chain(self, node):
        current = node
        while current["category"] == "VP":
            yield current
            children = [self.nodes[k] for k in current["children"]]
            current = next((child for child in children if child["category"]=="VP"), {})
            if not current:
                break

    def close_unary(self, start, stop):
        here = self.cells[start,stop]
        agenda = [i for values in here.values() for i in values]
        for identity in agenda:
            for spec in UNARY[(self.nodes[identity]["category"],)]:
                result = self.combine(start,stop,spec,(identity,))
                if result:
                    agenda.append(result["id"])


def parse(tokens, verb_forms=(), syntax_hint=None, *, max_nodes=1800, width=6, work_limit=14000, max_tokens=72):
    """Build a bounded span/category chart without changing the input boundaries."""
    if not all(type(x) is int and x > 0 for x in (max_nodes,width,work_limit,max_tokens)):
        raise ValueError("parse bounds must be positive integers")
    tokens = tuple(tokens)
    hints = {(x["head"], x["dependent"], x["relation"]) for x in (syntax_hint or ())}
    chart = Chart(tokens, hints, max_nodes, width, work_limit)
    if len(tokens) > max_tokens:
        return {"nodes":{},"roots":[],"clauses":[],"status":"LIMITED",
                "limits":{"token_cap":len(tokens)-max_tokens},"attempts":0,"version":VERSION}
    verb_forms = frozenset(verb_forms)
    for pos, tok in enumerate(tokens):
        for cat, w in sorted(levels(tok, verb_forms).items()):
            pending = ("UNKNOWN_LEXEME",) if w < 0 else ()
            chart.add(pos,pos+1,cat,"TOKEN",cat,pos,(),w,pending)
        chart.close_unary(pos,pos+1)
    n = len(tokens)
    # Increasing raw span length makes the chart acyclic. Retention caps
    # discard only alternatives, not already-referenced daughters.
    for length in range(2,n+1):
        if chart.attempts > work_limit or len(chart.nodes) >= max_nodes:
            chart.dropped["unfinished_lengths"] += n-length+1
            break
        for l in range(0,n-length+1):
            h = l+length
            for mid in range(l+1,h):
                left = chart.cells.get((l,mid),{})
                right = chart.cells.get((mid,h),{})
                for x, y in product(left, right):
                    for spec in BINARY.get((x,y),()):
                        pairs = product(left[x], right[y])
                        for a,b in pairs:
                            chart.combine(l,h,spec,(a,b))
            chart.close_unary(l,h)
    def ranked(items):
        return sorted(items,key=lambda node:(bool(node["pending"]),-node["score"],node["id"]))
    root_buckets = chart.cells.get((0,n),{})
    clauses = ranked([node for node in chart.nodes.values() if node["category"] == "S"])
    roots = ranked([chart.nodes[i] for cat in ("ROOT","S","NP","VP","AP","PP")
                    for i in root_buckets.get(cat,())])
    if not roots:
        status = "LIMITED" if chart.dropped else "INCOMPLETE"
    elif any(node["category"] == "S" and not node["pending"]
             or node["rule"] in {"STCN01:ending", "STCN01:document"} and not node["pending"] for node in roots):
        status = "COMPLETE_SYNTAX"
    else:
        status = "PARTIAL" if any(node["pending"] for node in roots) else "PHRASE"
    return {"nodes":chart.nodes,"roots":[x["id"] for x in roots],
            "clauses":[x["id"] for x in clauses],"status":status,"limits":dict(chart.dropped),
            "attempts":chart.attempts,"hint_receipt":{"provided":len(hints),"matched":dict(chart.matched_hints),
                                                       "rejected":dict(chart.incompatible_hints)},
            "version":VERSION}
