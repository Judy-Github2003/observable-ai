"""Standalone reference-IR realization study. Codex, 2026-12-02.

From the research directory run python -B -X utf8 -m tests.realization_study.
The scorer checks observable Mandarin role, scope and information order
without using SCV2 parsing, realization grammar tables, benchmark gold, or
equating a whole expected string to the actual output.
"""

from collections import Counter
from dataclasses import dataclass
import json
from time import perf_counter

from scv2.realization import realize_detailed


ACTORS = ("林浩", "夏敏", "郭彦", "卢蓉", "周远")
OTHERS = ("何淇", "梁雪", "陈洵", "赵岳", "汤兰")
BOOKS = ("游记", "译稿", "手抄本", "地图集", "故事集", "歌谱", "连环画", "图鉴", "年鉴", "说明册")
ARTIFACTS = ("围巾", "托盘", "盖子", "短靴", "餐盒", "桌布", "地毯", "碟子", "花盆", "铁壶")
PLACES = ("礼堂", "展厅", "花园", "县城", "礼宾处", "营地", "球馆", "码头", "操场", "仓库")
FOODS = ("李子", "糖饼", "番薯", "玉米", "南瓜", "胡桃", "甘蔗", "烤饼", "柿子", "粽子")
MODIFIERS = ("旧", "新", "薄", "厚", "红")


def entity(name, semantic_type, **features):
    return {"kind": "entity", "name": name, "type": semantic_type, **features}


def event(key, *, aspect=None, **roles):
    return {"kind": "event", "predicate": key, "aspect": aspect, "roles": roles}


def operator(key, *args):
    return {"kind": "operator", "operator": key, "args": list(args)}


@dataclass(frozen=True, slots=True)
class Case:
    family: str
    graph: dict
    anchors: tuple
    style: str = "neutral"
    forbidden: tuple = ()
    terminal: tuple = ("。",)

    def accept(self, wording):
        if not wording or not wording.endswith(self.terminal):
            return False
        if any(word in wording for word in self.forbidden):
            return False
        position = 0
        for choices in self.anchors:
            options = choices if isinstance(choices, tuple) else (choices,)
            hits = [(start, len(word)) for word in options if (start := wording.find(word, position)) >= 0]
            if not hits:
                return False
            start, length = min(hits)
            position = start + length
        return True


def reference_cases():
    """Twenty reference families with lexical variation held within each family.

    Authorship covers the twenty rule/marker assertions; the fifty cases per
    assertion are synthetic instances, never individually reviewed examples.
    """
    for index in range(50):
        cohort, example = divmod(index, 10)
        actor, other = ACTORS[cohort], OTHERS[(cohort + example) % len(OTHERS)]
        book, artifact, place, food = BOOKS[example], ARTIFACTS[example], PLACES[example], FOODS[example]
        person, peer, reading = entity(actor, "person"), entity(other, "person"), entity(book, "book")
        object_ = entity(artifact, "artifact")
        read = event("read", agent=person, theme=reading)
        give = event("give", agent=person, recipient=peer, theme=reading)
        eat = event("eat", agent=peer, theme=entity(food, "food"))
        reading_words = (actor, ("读", "阅读"), book)
        eating_words = (other, "吃", food)
        variable = {"kind": "variable", "type": "person"}

        yield Case("typed-active", read, reading_words, forbidden=("被", "把", "不"))
        yield Case("typed-passive", event("wash", agent=person, theme=object_, aspect="perfective"),
                   (artifact, "被", actor, "洗", "了"), style="passive", forbidden=("把",))
        yield Case("disposal-three-roles", give, (actor, "把", book, ("交给", "给"), other), style="ba")
        yield Case("active-lending-not-gift", event("lend", agent=person, theme=reading, recipient=peer),
                   (actor, ("借给", "出借"), other, book), forbidden=("送给", "归还"))
        yield Case("placement-passive", event("place", agent=person, theme=object_,
                                             location=entity(place, "venue", region="inside")),
                   (artifact, "被", actor, "放在", place, "里"), style="passive")
        yield Case("directional-motion", event("arrive", agent=person, destination=entity(place, "venue")),
                   (actor, ("到", "抵达", "到达"), place), forbidden=("离开", "从"))
        yield Case("possible", operator("possible", read),
                   (actor, ("可能", "也许"), ("读", "阅读"), book), forbidden=("一定", "不"))
        yield Case("negation-wide", operator("negation", operator("possible", read)),
                   (actor, "不", "可能", ("读", "阅读"), book), forbidden=("可能不",))
        yield Case("possible-wide", operator("possible", operator("negation", read)),
                   (actor, "可能", "不", ("读", "阅读"), book), forbidden=("不可能",))
        yield Case("conditional", operator("conditional", eat, read),
                   ("如果", *eating_words, "，", actor, "就", ("读", "阅读"), book), forbidden=("因为",))
        yield Case("causal", operator("cause", eat, read),
                   ("因为", *eating_words, "所以", *reading_words), forbidden=("如果",))
        yield Case("concessive", operator("contrast", eat, read),
                   ("虽然", *eating_words, ("但是", "但"), *reading_words))
        yield Case("negative-direct-quotation", operator("quote", peer, operator("negation", read)),
                   (other, "说", "“", actor, "不", ("读", "阅读"), book, "”"), terminal=("。”",))
        modified = entity(book, "book", modifiers=[MODIFIERS[cohort]])
        yield Case("question-actor", operator("question", event("read", agent=variable, theme=modified)),
                   ("谁", ("读", "阅读"), MODIFIERS[cohort], book), terminal=("？",), forbidden=("吗",))
        yield Case("question-recipient", operator("question", event(
            "give", agent=person, recipient=variable, theme=reading)),
            (actor, ("给", "交给"), "谁", book), terminal=("？",), forbidden=("吗",))
        experienced = {**event("read", agent=person, theme=reading, aspect="experiential"), "time": "去年"}
        yield Case("past-experience", experienced, (actor, "去年", ("读", "阅读"), "过", book),
                   forbidden=("正在", "了"))
        quantity, digit = cohort + 2, "两三四五六"[cohort]
        definite = entity(book, "book", quantity=quantity, determiner="distal")
        yield Case("quantified-deictic", event("read", agent=person, theme=definite),
                   (actor, ("读", "阅读"), "那", (digit, "二") if quantity == 2 else digit, "本", book))
        dependent = entity(book, "book", attributed_to=peer)
        yield Case("genitive-association", event("read", agent=person, theme=dependent),
                   (actor, ("读", "阅读"), other, "的", book))
        relative = entity(book, "book", relative={
            "predicate": "read", "head_role": "theme", "roles": {"agent": peer},
            "adverbial": "正在", "aspect": None,
        })
        yield Case("relative-bound-gap", event("return-item", agent=person, theme=relative),
                   (actor, ("归还", "还"), other, "正在", ("读", "阅读"), "的", book))
        yield Case("temporal-order", operator("temporal_order", read, give),
                   ("先", *reading_words, "再", actor, "给", other, book))


def run():
    categories, fail_examples = {}, []
    identities = set()
    latencies = []
    operation_ids = set()
    for case in reference_cases():
        identity = json.dumps((case.style, case.graph), ensure_ascii=False, sort_keys=True)
        if identity in identities:
            raise ValueError(f"duplicate reference graph and style: {case.family}")
        identities.add(identity)
        metrics = categories.setdefault(case.family, Counter())
        metrics["unique_references"] += 1
        start = perf_counter()
        result = realize_detailed(case.graph, case.style)
        latencies.append((perf_counter() - start) * 1000)
        operation_ids.update(result.operations)
        verdict = case.accept(result.text)
        metrics["realized"] += result.status == "REALIZED"
        metrics["licensed_marker_and_order_check"] += verdict
        if not verdict and len(fail_examples) < 20:
            fail_examples.append({"family": case.family, "status": result.status,
                                  "text": result.text, "reason": result.reason})
        if verdict:
            first = case.anchors[0]
            choices = first if isinstance(first, tuple) else (first,)
            mutation = result.text
            for word in choices:
                mutation = mutation.replace(word, "〔缺〕")
            metrics["marker_or_participant_deletion_rejected"] += not case.accept(mutation)
    lead = entity("林浩", "person")
    book = entity("游记", "book")
    plain = event("read", agent=lead, theme=book)
    negative = {
        "missing_required_role": event("give", agent=lead, theme=book),
        "wrong_role_type": event("read", agent=book, theme=lead),
        "unlicensed_operator": operator("undefined", plain),
        "negated_perfective": operator("not_actual", {**plain, "aspect": "perfective"}),
        "unsupported_event": event("not-known", agent=lead),
    }
    negative_results = {label: realize_detailed(case).reason for label, case in negative.items()}
    latencies.sort()
    return {
        "scope": "reference IR only; no input parsing and no roundtrip scoring",
        "origin": "20 teacher-authored family checks expanded deterministically over invented reference scenarios",
        "independent_checker": "separate projected role/marker/order assertions; Codex authored both sides",
        "cases": len(identities), "families": categories,
        "realization_operations_observed": sorted(operation_ids),
        "latency_ms": {"p50": latencies[len(latencies) // 2], "p95": latencies[int(len(latencies) * 0.95)]},
        "negative_controls": negative_results, "failed_examples": fail_examples,
    }


if __name__ == "__main__":
    report = run()
    print(json.dumps(report, indent=2, ensure_ascii=False))
    if report["failed_examples"] or any(not reason for reason in report["negative_controls"].values()):
        raise SystemExit(1)
