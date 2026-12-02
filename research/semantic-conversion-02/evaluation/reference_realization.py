"""Codex, 2026-12-02: evaluator-only R03 graph-to-Mandarin reference study.

All references are controlled, teacher-authored graphs, outside the sealed raw
language benchmark. The scorer checks lexical role/scope/order obligations and
does not invoke either parser, renderer tables, or renderer trace for scoring.
"""
from argparse import ArgumentParser
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from importlib import import_module
from itertools import product
import json
from pathlib import Path
import sys
from time import perf_counter


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
PEOPLE = ("小周", "科研员", "邻居", "记者", "周老师")
RECIPIENTS = ("小马", "图书管理员", "编辑", "同学")
BOOKS = ("画册", "地图", "手册", "教材")
SCHOOLS = ("学生", "研究员", "教师", "护士", "司机")
ROOMS = ("西侧办公室", "南阅览室", "东仓库", "北会议室", "旧资料馆")
OTHER_ROOMS = ("楼上教室", "储藏室", "接待室", "服务台")


def noun(name, typ="person", **extra):
    return {"kind": "entity", "name": name, "type": typ, "modifiers": [], **extra}


def event(key, *, aspect=None, **roles):
    return {"kind": "event", "predicate": key, "roles": roles, "aspect": aspect}


def operator(key, *args):
    return {"kind": "operator", "operator": key, "args": list(args)}


def quantifier(key, domain, role, body, role_event):
    identity = "q:" + role
    role_event["roles"][role] = {"kind": "variable", "name": identity, "variable_id": identity,
                                 "type": domain["type"], "quantified": True}
    return {"kind": "operator", "operator": key, "args": [domain, body],
            "binder": {"role": role, "variable_id": identity}}


@dataclass(frozen=True)
class Check:
    family: str
    graph: dict
    ordered: tuple
    critical: int
    swap: tuple | None
    style: str = "neutral"
    unsupported: bool = False


def cases():
    for i, j in product(range(5), range(4)):
        first, second, book = PEOPLE[i], RECIPIENTS[j], BOOKS[j]
        a, b, thing = noun(first), noun(second), noun(book, "book")
        location, new_location = noun(ROOMS[i], "room"), noun(OTHER_ROOMS[j], "room")
        theme = noun("木匣", "container")
        buy = event("buy", agent=a, theme=thing)
        give = event("give", agent=a, theme=thing, recipient=b, aspect="了")
        gift = event("gift", agent=a, theme=thing, recipient=b)
        lend = event("lend", agent=a, theme=thing, recipient=b, aspect="了")
        read = event("read", agent=b, theme=thing)
        drink = event("drink", agent=a, theme=noun("花茶", "liquid"))
        location_old = event("located", theme=theme, location=location)
        location_new = event("located", theme=theme, location=new_location)

        yield Check("active-transfer", give, (first, "给", second, book), 2, (0, 2))
        yield Check("disposal-gift", gift, (first, "把", book, "送给", second), 1, (0, 4), "ba")
        yield Check("passive-loan", lend, (book, "被", first, "借给", second), 1, (2, 4), "passive")
        yield Check("coherent-shared-role-sequence", operator("sequence", buy, gift),
                    ("先", first, "买", book, "然后", first, "送给", second, book), 4, (2, 6))
        yield Check("negated-second-event", operator("sequence", buy, operator("not_actual", gift)),
                    (first, "买", book, "然后", first, ("没", "没有"), "送给", second, book), 5, (2, 6))
        correction = event("located", theme=noun(PEOPLE[i]), location=new_location)
        yield Check("explicit-location-correction", operator("correction", correction),
                    (("更正", "不对"), first, "在", OTHER_ROOMS[j]), 0, (1, 3))
        yield Check("old-and-new-location-order", operator("correction", location_old, location_new),
                    (ROOMS[i], "准确地说", OTHER_ROOMS[j]), 1, (0, 2))

        values = (first, "喝", "花茶")
        effect = (second, "读", book)
        yield Check("ordinary-condition", operator("conditional", drink, read),
                    ("如果", *values, second, "就", "读", book), 5, (1, 4))
        yield Check("sufficient-condition", operator("sufficient_condition", drink, read),
                    ("只要", *values, second, "就", "读", book), 0, (1, 4))
        yield Check("necessary-condition", operator("necessary_condition", drink, read),
                    ("只有", *values, second, "才", "读", book), 5, (1, 4))
        yield Check("hypothetical-concession", operator("concession", drink, read),
                    (("即使", "即便"), *values, second, "也", "读", book), 0, (1, 4))
        yield Check("counterfactual", operator("counterfactual", drink, read),
                    ("要不是", *values, second, "就", "读", book), 0, (1, 4))
        yield Check("cause-before-effect", operator("cause", drink, read),
                    ("因为", *values, "所以", *effect), 4, (1, 5))
        yield Check("purpose-after-action", operator("purpose", drink, read),
                    (*values, "以便", *effect), 3, (0, 4))
        yield Check("parallel-not-sequence", operator("simultaneous", drink, read),
                    (*values, "同时", *effect), 3, (0, 4))
        yield Check("temporal-order", operator("temporal_order", drink, read),
                    ("先", *values, "再", *effect), 4, (1, 5))

        domain = noun(SCHOOLS[i])
        narrow_leaf = event("read", agent=domain, theme=thing, aspect="过")
        narrow = quantifier("forall", domain, "agent", operator("not_actual", narrow_leaf), narrow_leaf)
        yield Check("forall-over-event-negation", narrow,
                    ("每", SCHOOLS[i], "没", "读", "过", book), 2, (1, 5))
        wide_leaf = event("read", agent=domain, theme=thing, aspect="过")
        wide = operator("negation", quantifier("forall", domain, "agent", wide_leaf, wide_leaf))
        yield Check("negation-over-forall", wide,
                    (("并不是", "并非"), "每", SCHOOLS[i], "读", "过", book), 0, (2, 5))
        exist_leaf = event("read", agent=domain, theme=thing)
        exist = quantifier("exists", domain, "agent", exist_leaf, exist_leaf)
        yield Check("existential-domain", exist,
                    (("有些", "一些"), SCHOOLS[i], "读", book), 0, (1, 3))
        dual_leaf = event("read", agent=domain, theme=thing)
        inner = quantifier("exists", thing, "theme", dual_leaf, dual_leaf)
        mixed = quantifier("forall", domain, "agent", inner, dual_leaf)
        yield Check("unlicensed-double-quantifier-scope", mixed, (), 0, None, unsupported=True)

        relative_body = {"kind": "event", "predicate": "read", "roles": {"agent": b},
                         "aspect": "过", "missing_roles": ["theme"]}
        relation = operator("not_actual", relative_body)
        modified = noun(book, "book", relative={
            "predicate": "read", "head_role": "theme", "roles": {"agent": b}, "scoped_body": relation
        })
        yield Check("negative-relative-gap", event("buy", agent=a, theme=modified),
                    (first, "买", second, "没", "读", "过", "的", book), 3, (0, 2))
        pivotal = event("cause-action", agent=a, recipient=b, content=read)
        yield Check("pivotal-local-controller", pivotal, (first, ("让", "使", "令"), second, "读", book),
                    2, (0, 2))
        negative_pivotal = event("cause-action", agent=a, recipient=b, content=operator("not_actual", read))
        yield Check("pivotal-with-negative-content", negative_pivotal,
                    (first, ("让", "使", "令"), second, "没", "读", book), 3, (0, 2))

        question = operator("question", event("read", agent={"kind": "variable", "name": "谁", "type": "person"},
                                              theme=thing))
        yield Check("direct-quotation-with-local-question", operator("quote", a, question),
                    (first, "说", "“", "谁", "读", book, "？", "”"), 7, (0, 3))
        yield Check("document-segment-order", {"kind": "document", "segments": [
            {"status": "RESOLVED", "graph": drink}, {"status": "RESOLVED", "graph": read}
        ]}, (*values, ("。", "；", "\n"), *effect), 3, (0, 4))


def align(wording, requirements):
    if not wording:
        return None
    cursor, observed = 0, []
    for choices in requirements:
        alternatives = (choices,) if isinstance(choices, str) else choices
        hits = [(at, marker) for marker in alternatives if (at := wording.find(marker, cursor)) >= 0]
        if not hits:
            return None
        start, token = min(hits, key=lambda item: (item[0], -len(item[1])))
        observed.append((start, token))
        cursor = start + len(token)
    return observed


def drop(wording, item):
    start, token = item
    return wording[:start] + wording[start + len(token):]


def swap(wording, left, right):
    a, b = sorted((left, right))
    return wording[:a[0]] + b[1] + wording[a[0] + len(a[1]):b[0]] + a[1] + wording[b[0] + len(b[1]):]


def score_cases(data, render):
    totals, families, reasons = Counter(), {}, Counter()
    for case in data:
        totals["references"] += 1
        family = families.setdefault(case.family, Counter())
        family["references"] += 1
        result = render(case.graph, style=case.style)
        if result.text is None or result.status != "REALIZED":
            label = "expected_declined" if case.unsupported else "otherwise_unsupported"
            totals[label] += 1
            family[label] += 1
            reasons[result.reason or result.status] += 1
            continue
        totals["rendered"] += 1
        family["rendered"] += 1
        if case.unsupported:
            family["unsafe_overstatement"] += 1
            totals["unsafe_overstatement"] += 1
            continue
        match = align(result.text, case.ordered)
        if match is None:
            family["lexical_direction_or_scope_mismatch"] += 1
            totals["lexical_direction_or_scope_mismatch"] += 1
            continue
        totals["marker_semantics_pass"] += 1
        family["marker_semantics_pass"] += 1
        negative = drop(result.text, match[case.critical])
        if align(negative, case.ordered) is None:
            totals["removal_negative_rejected"] += 1
            family["removal_negative_rejected"] += 1
        totals["removal_negatives"] += 1
        if case.swap is not None:
            first, second = (match[index] for index in case.swap)
            negative = swap(result.text, first, second)
            if align(negative, case.ordered) is None:
                totals["order_negative_rejected"] += 1
                family["order_negative_rejected"] += 1
            totals["order_negatives"] += 1
    return {"totals": totals, "families": families, "refusal_reasons": reasons}


def run(output, baseline_module=None):
    from scvc02.realization import realize_detailed
    data = tuple(cases())
    ordered = tuple(json.dumps(item.graph, ensure_ascii=False, sort_keys=True,
                               separators=(",", ":")) for item in data)
    assert len(data) == len(set(ordered)) == 500, (len(data), len(set(ordered)))
    began = perf_counter()
    candidate = score_cases(data, realize_detailed)
    result = {
        "origin": "25 teacher-authored families × 20 distinct controlled graph scenarios",
        "reference_graphs_sha256": sha256("\n".join(ordered).encode("utf-8")).hexdigest(),
        "metric": "ordered lexical role, scope and discourse obligations; no parser roundtrip",
        "independent_human_review": False,
        "sealed_suite_contact": False,
        "candidate": candidate,
        "elapsed_s": round(perf_counter() - began, 6),
    }
    if baseline_module:
        sys.path.insert(0, str(baseline_module))
        archived_renderer = import_module("scv2.realization").realize_detailed
        result["baseline_scv2"] = score_cases(data, archived_renderer)
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(result, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write("\n")
    return result


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--baseline-module", type=Path)
    opts = cli.parse_args()
    report = run(opts.out, opts.baseline_module)
    for arm in ("candidate", "baseline_scv2"):
        if arm in report:
            print(arm, json.dumps(report[arm]["totals"], ensure_ascii=False))
