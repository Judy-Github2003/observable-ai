"""Codex, 2026-12-02. Declared request witnesses for mechanism counterfactuals."""
from argparse import ArgumentParser
from json import dumps
from pathlib import Path
import sys

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE.parents[2] / "semantic-conversion-02"))

from scvc02.engine import Engine
from solver01.engine import SolverEngine

CASES = (
    ("trigger", "一旦小王买了书，小李便看见了书"),
    ("trigger-negated", "一旦小李买书，小王便没有看到苹果"),
    ("subordinator", "倘然小王吃苹果，小李则买书"),
    ("non-trigger", "一旦小明不存在，便给苹果"),
    ("concession", "不论小王买书，小李仍旧看见了书"),
    ("additive-share", "小王买了书，而且交给了小李"),
    ("ordered-share", "先小李买了书，随后交给了小王"),
    ("no-share-under-negation", "小王没有买书，而且交给了小李"),
    ("no-share-across-quote", "小王说“小李买书”，而且交给了老师"),
    ("two-scopes", "如果小王买书，那么小李看见书，而且小王交书给小李"),
    ("native-simple", "学校召开会议"),
    ("native-locative", "学校发生事故"),
    ("native-control", "老师鼓励小王学习"),
    ("native-control-second", "老师提醒小王吃苹果"),
    ("native-control-negative", "老师鼓励苹果看书"),
    ("normal-old", "小王吃苹果"),
    ("bounded", "小李将苹果交给小王"),
)

VARIANTS = {
    "frozen": None, "shadow": (), "proof": (), "forest": (), "csp": (), "recursive": (),
    "native": (), "score-only": (), "no-validator": ("validator",), "no-forest": ("forest",),
    "old-retention": ("retention",), "no-csp": ("csp",), "no-propagation": ("type-propagation",),
    "no-role-filter": ("role-constraints",), "no-scope-search": ("scope-constraints",),
    "no-recursion": ("recursion",), "no-native": ("native-typed-frames",),
    "no-recovery": ("recovery",),
}


def main():
    p = ArgumentParser(description=__doc__)
    for name in ("source", "overlay", "context-overlay", "output"):
        p.add_argument("--" + name, type=Path)
    args = p.parse_args()
    network = []

    def deny(event, _):
        if event.startswith("socket."):
            network.append(event)
            raise RuntimeError(event)

    sys.addaudithook(deny)
    records = {}
    for mode, disabled in VARIANTS.items():
        params = {"source_path": args.source, "overlay": args.overlay, "context_overlay": args.context_overlay}
        if disabled is None:
            engine = Engine(**params)
        else:
            stage = "proof" if mode == "shadow" else mode if mode in {"proof", "forest", "csp", "recursive"} else "native"
            engine = SolverEngine(**params, stage=stage, disabled=disabled, shadow=mode in {"shadow", "score-only"})
        for route in ("a", "b", "joint"):
            for ident, text in CASES:
                run = engine.parse(text, route, budget=1 if ident == "bounded" else 2048,
                                   trace=True, diagnostic=True)
                trace = run["trace"]
                records.setdefault(mode, {}).setdefault(route, {})[ident] = {
                    "status": run["status"], "graph": run["graph"],
                    "coverage": trace.get("coverage"), "reason": trace.get("solver_reason"),
                    "top": [row["graph"] for row in run["candidates"][:2]],
                    "csp": [work.get("csp") for work in trace.get("branches", ())],
                    "forest": {k: v for k, v in (trace.get("forest") or {}).items() if k != "omissions"},
                    "proof_rules": sorted({step["rule"] for step in trace.get("proof", {}).get("steps", {}).values()}),
                }
        if engine.sources:
            engine.sources.close()
    result = {"authored_inputs": dict(CASES), "modes": records, "socket_events": network}
    args.output.write_text(dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
