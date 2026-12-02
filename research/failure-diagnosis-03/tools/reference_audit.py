"""Codex, 2026-12-02. Freeze the blinded reference panel and perform a surface/structure review."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
from unicodedata import normalize
import json


HISTORICAL = "failure-diagnosis-02/private/census/capability-v1"
POLICY = "A: Chinese cue, literal span, role inventory and structural shape audit; no prediction input"
CUES = {
    "conditional": ("如果", "若", "假如", "要是", "的话", "就", "除非", "不然"),
    "unless": ("除非", "不然"), "necessary_condition": ("只有", "才"), "sufficient_condition": ("只要", "就"),
    "temporal_order": ("之后", "以前", "以后", "随后", "然后", "先", "再"),
    "before": ("之后", "之前", "随后", "然后", "先", "再", "后来", "以后"),
    "sequence": ("之后", "之前", "随后", "然后", "先", "再", "接着"),
    "overlap": ("同时", "同步", "一边", "一起", "的同时"),
    "simultaneous": ("同时", "同步", "一边", "一起"),
    "negation": ("没", "未", "不", "否认", "无"),
    "cause": ("因为", "所以", "导致", "使", "致使", "由于", "因此"),
    "contrast": ("但", "虽然", "却", "还是"), "concession": ("虽然", "尽管", "仍然", "还是"),
}


def rows(path):
    with path.open(encoding="utf-8-sig") as handle:
        return list(map(json.loads, (line for line in handle if line.strip())))


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def prepare(build, out):
    source = build / HISTORICAL
    inputs = {item["id"]: item["turns"] for item in rows(source / "inputs.jsonl")}
    refs = rows(source / "references.jsonl")
    high = [item for item in refs if item["reference_reliability"] == "reference_review_needed"]
    if len(high) != 80:
        raise ValueError("historical 80-item high-risk panel differs")
    lows = defaultdict(list)
    for item in refs:
        if item not in high and item["positive"]:
            lows[item["level"]].append(item)
    control = []
    for level, group in sorted(lows.items()):
        quota = 3 if level < 4 else 2
        control.extend(sorted(group, key=lambda row: digest(["fda03 low control", row["id"]]))[:quota])
    if len(control) != 20:
        raise ValueError("need 20 low risk controls")
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf8", newline="\n") as exam:
        for item in [*high, *control]:
            exam.write(json.dumps({"id": item["id"], "reference": item, "turns": inputs[item["id"]]},
                                  ensure_ascii=False, separators=(",", ":")) + "\n")
    print("100 reference-only cases (80 high risk, 20 low-risk).")


def literal(text, name):
    value = normalize("NFKC", name)
    normal = normalize("NFKC", text)
    found = []
    start = 0
    while (pos := normal.find(value, start)) >= 0:
        found.append([pos, pos + len(value)])
        start = pos + 1
    return found


def visit(node, depth=0):
    if isinstance(node, dict):
        yield node, depth
        for arg in node.get("args", []):
            yield from visit(arg, depth + 1)
        for item in node.get("roles", {}).values():
            yield from visit(item, depth + 1)


def review_one(row):
    text = "\n".join(row["turns"])
    aim = row["reference"]["aim"]
    graph = aim.get("graph")
    flags = []
    alternatives = []
    witnesses = {}
    nodes = list(visit(graph))
    roles = 0
    for node, depth in nodes:
        op = node.get("operator")
        if op in CUES:
            found = [cue for cue in CUES[op] if cue in text]
            if not found:
                flags.append("SCOPE_CUE_NOT_EXPLICIT:" + op)
            witnesses.setdefault("operator_cues", {})[op] = found
        if op == "conditional" and "除非" in text:
            alternatives.append("review an unless structure or the polarity of the negated antecedent")
            flags.append("UNLESS_NORMALIZATION_REVIEW")
        for value in node.get("roles", {}).values():
            roles += 1
            atom = value if isinstance(value, str) else value.get("name") if isinstance(value, dict) else None
            if atom:
                spans = literal(text, atom)
                witnesses.setdefault("role_literal_nfkc_spans", {})[atom] = spans
                if not spans:
                    flags.append("ROLE_REQUIRES_NONLITERAL_ALIGNMENT")
                elif len(spans) > 1:
                    flags.append("MULTIPLE_ROLE_OCCURRENCES")
    if (answer := aim.get("answer")) and answer.get("target"):
        target = answer["target"]
        premise_spans = [literal(turn, target) for turn in row["turns"][:-1]]
        witnesses["prior_target_literal_per_turn"] = premise_spans
        if not any(premise_spans):
            flags.append("ANSWER_NEEDS_NORMALIZATION_OR_EXTERNAL_SUPPORT")
        if any(cue in text for cue in ("更正", "不过", "听说", "据说", "传闻", "可能", "或许")):
            flags.append("COMMITMENT_PATH_REVIEW")
            alternatives.append("retain a competing/unsupported reading until the path is checked")
        if any(len(spans) > 1 for spans in premise_spans):
            flags.append("MULTIPLE_ANSWER_OCCURRENCES")
    if not graph and "answer" not in aim:
        atom = aim.get("span_text")
        if atom and not literal("".join(char for char in text if not char.isspace()), atom):
            flags.append("SPAN_REQUIRES_ALIGNMENT")
    certificate = {
        "reference_structure_status": "REFERENCE_TREE_WITNESS_NOT_MINIMAL" if nodes else "NO_GRAPH_REFERENCE",
        "reference_depth_measured": max((n for _, n in nodes), default=None),
        "declared_nominal_or_graph_depth": row["reference"]["depth"], "role_ports": roles,
        "event_nodes": sum("predicate" in node for node, _ in nodes),
        "operator_nodes": sum("operator" in node for node, _ in nodes),
        "required_vocab": sorted({name for node, _ in nodes if (name := node.get("predicate") or node.get("operator"))}),
        "turns": len(row["turns"]), "cross_turn_lower_bound": None,
        "lexical_stratum": row["reference"]["lexical_stratum"],
        "structure_stratum": row["reference"]["structure_stratum"],
        "distinct_valid_readings_lower_bound": None,
        "search_space_bound": None, "actual_e3_minimum_unknown": True,
    }
    return {"case_id": row["id"], "level": row["reference"]["level"], "flags": sorted(set(flags)),
            "alternative_review": sorted(set(alternatives)), "certainty": "NEEDS_ADJUDICATION" if flags else "SURFACE_SUPPORTED",
            "reference_sha256": digest(aim), "witnesses": witnesses, "difficulty": certificate}


def review(panel, private, report):
    all_rows = rows(panel)
    if len(all_rows) != len({item["id"] for item in all_rows}) or len(all_rows) != 100:
        raise ValueError("expected immutable 100-case panel")
    deemed = [review_one(row) for row in all_rows]
    counts = Counter((item["level"], item["certainty"]) for item in deemed)
    cases = Counter(flag for item in deemed for flag in item["flags"])
    with private.open("x", encoding="utf8", newline="\n") as out:
        for item in deemed:
            out.write(json.dumps(item, ensure_ascii=False, separators=(",", ":")) + "\n")
    result = {"policy": POLICY, "status": "MODEL_ADJUDICATED_NOT_HUMAN", "cases": len(deemed),
              "panel_sha256": sha256(panel.read_bytes()).hexdigest(), "private_sha256": sha256(private.read_bytes()).hexdigest(),
              "by_level": {f"L{level}/{certainty}": count for (level, certainty), count in counts.items()},
              "flags": cases, "interpretation": "Procedural cue/shape screen. A flag requests adjudication; it does not invalidate a frozen label."}
    report.write_bytes((json.dumps(result, ensure_ascii=False, indent=2) + "\n").encode())


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--panel", type=Path, required=True)
    sub = parser.add_subparsers(dest="command", required=True)
    one = sub.add_parser("prepare")
    one.add_argument("--build", type=Path, required=True)
    two = sub.add_parser("review")
    two.add_argument("--private", type=Path, required=True)
    two.add_argument("--report", type=Path, required=True)
    a = parser.parse_args()
    if a.command == "prepare":
        prepare(a.build, a.panel)
    else:
        review(a.panel, a.private, a.report)
