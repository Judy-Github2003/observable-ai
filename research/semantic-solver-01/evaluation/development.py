"""Codex, 2026-12-02. Publicly specified, teacher-controlled development strata."""
from hashlib import sha256
from itertools import permutations, product
from json import dumps
from pathlib import Path
import sys


PEOPLE = ("小王", "小李", "小张", "老师", "学生")
THINGS = ("书", "苹果", "香蕉", "纸", "杯子", "木匣")
PLACES = ("学校", "教室", "箱子", "屋子")


def event(predicate, **roles):
    return dict(predicate=predicate, roles=roles)


def wrap(operator, *args):
    return dict(operator=operator, args=list(args))


def cases():
    for (a, b), thing in product(permutations(PEOPLE, 2), THINGS):
        give = event("give", agent=a, theme=thing, recipient=b)
        buy = event("buy", agent=a, theme=thing)
        see = event("see", experiencer=b, theme=thing)
        eat = event("eat", agent=b, theme=thing)
        a_buy, a_give, b_see = f"{a}买了{thing}", f"{a}把{thing}交给了{b}", f"{b}看见了{thing}"
        yield "flat:active", [a_buy], dict(graph=buy)
        yield "flat:disposal", [a_give], dict(graph=give)
        yield "shared:sequence", [f"{a_buy}，随后交给了{b}"], dict(graph=wrap("sequence", buy, give))
        yield "scope:necessity", [f"只有{a_buy}，{b}才看见{thing}"], dict(graph=wrap("necessary_condition", buy, see))
        yield "scope:reverse", [f"{b_see}，这是因为{a_buy}"], dict(graph=wrap("cause", buy, see))
        yield "scope:quote", [f"{a}说：“{b_see}”"], dict(graph=wrap("reported", {"name": a}, wrap("quote", see)))
        yield ("nested:negation", [f"如果{a_buy}，那么{b}没有看见{thing}"],
               dict(graph=wrap("conditional", buy, wrap("negation", see))))
        yield ("nested:binary", [f"如果{a_buy}，那么{b_see}，而且{a_give}"],
               dict(graph=wrap("conditional", buy, wrap("and", see, give))))
        yield "scope:before", [f"{a_buy}之前，{b_see}"], dict(graph=wrap("temporal_order", see, buy))
        yield ("shared:nested", [f"如果{a_buy}，那么{a_give}，接着{b_see}"],
               dict(graph=wrap("conditional", buy, wrap("sequence", give, see))))
        if thing in ("苹果", "香蕉"):
            yield "scope:alternative", [f"{b}吃了{thing}，或者{a_buy}"], dict(graph=wrap("or", eat, buy))
            yield "type:control", [f"{thing}把{a}吃了"], dict(status="UNKNOWN")
    for actor, thing, place in product(PEOPLE, THINGS, PLACES):
        put = event("place", agent=actor, theme=thing, location=place + "里")
        yield "flat:location", [f"{actor}把{thing}放在{place}里"], dict(graph=put)


def main(out):
    out.mkdir(parents=True, exist_ok=True)
    inputs, references = [], []
    seen = set()
    for family, turns, gold in cases():
        key = tuple(turns)
        if key in seen:
            continue
        seen.add(key)
        ident = "ss01-dev-" + str(len(inputs) + 1).zfill(5)
        inputs.append(dict(id=ident, turns=turns))
        references.append(dict(id=ident, group=family, reference=gold, origin="teacher_controlled"))
    for name, rows in (("inputs", inputs), ("references", references)):
        with (out / f"{name}.jsonl").open("x", encoding="utf-8", newline="\n") as file:
            file.writelines(dumps(row, ensure_ascii=False) + "\n" for row in rows)
    print(len(inputs), sha256((out / "inputs.jsonl").read_bytes()).hexdigest())


if __name__ == "__main__":
    main(Path(sys.argv[1]))
