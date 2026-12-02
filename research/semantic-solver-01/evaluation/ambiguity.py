"""Codex, 2026-12-02. Freeze-independent, controlled ambiguity witnesses.

The scaffold explicitly allows either attachment. These are mechanism probes,
using authored projections of named participant identity, not blind data.
"""
from itertools import permutations, product
import json
from pathlib import Path
import sys

from development import event, wrap


def main(root):
    root.mkdir(exist_ok=False, parents=True)
    cases = []
    for actors, theme in product(permutations(("小王", "小李", "小张", "老师", "学生"), 3), ("书", "梨")):
        a, b, c = actors
        text = f"如果{a}买{theme}，那么{b}看见{theme}，而且{c}看见{theme}"
        l = event("buy", agent=a, theme=theme)
        first = event("see", experiencer=b, theme=theme)
        last = event("see", experiencer=c, theme=theme)
        alternatives = [wrap("and", wrap("conditional", l, first), last),
                        wrap("conditional", l, wrap("and", first, last))]
        cases.append((text, alternatives))
    for name in ("inputs", "references"):
        with (root / f"{name}.jsonl").open("x", encoding="utf-8", newline="\n") as stream:
            for i, (text, alternatives) in enumerate(cases):
                ident = f"ss01-ambiguity-{i + 1:03d}"
                data = (dict(id=ident, turns=[text]) if name == "inputs" else
                        dict(id=ident, group="controlled:conditional-conjunction-attachment",
                             reference=dict(status="AMBIGUOUS", graphs=alternatives)))
                stream.write(json.dumps(data, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
