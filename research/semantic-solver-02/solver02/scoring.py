"""Codex, 2026-12-02. Independent evidence and continuous semantic factors."""
from dataclasses import dataclass, replace
from hashlib import sha256
from math import isfinite, tanh

from scvc02.engine import canonical

VERSION = "SS02:score:1"
HARD = frozenset(("SCOPE_CYCLE", "OPERATOR_ARITY", "DANGLING_VARIABLE",
                  "DUPLICATE_BINDER_ID", "UNSCOPED_QUERY_VARIABLE", "INCONSISTENT_OPEN_SLOTS",
                  "UNKNOWN_OPERATOR", "UNREGISTERED_NODE_KIND", "UNDECLARED_ROLE",
                  "INVALID_DOCUMENT_SPAN", "INVALID_EVIDENCE_SPAN", "INVALID_QUANTITY",
                  "INVALID_MODIFIERS", "INVALID_RELATIVE_SCOPE", "RELATIVE_ROLE_OCCUPIED"))
TYPE = frozenset(("ROLE_TYPE_MISMATCH", "OPERATOR_OPERAND_TYPE", "QUANTIFIER_DOMAIN_TYPE",
                  "QUERY_VARIABLE_TYPE_MISMATCH", "RELATIVE_HEAD_TYPE_MISMATCH",
                  "REPORT_SPEAKER_TYPE", "UNSUPPORTED_ENTITY", "UNSUPPORTED_VARIABLE_TYPE"))
OPEN = frozenset(("MISSING_REQUIRED_ROLE", "UNRESOLVED_OPEN_SLOTS", "OPEN_DOCUMENT_SEGMENT",
                  "OPEN_PROPOSITION_OPERAND", "UNKNOWN_FRAME", "VALIDATION_BUDGET",
                  "QUANTIFIER_ROLE_NOT_BOUND", "FRAGMENT_ROOT"))
SCOPE = frozenset(("UNLICENSED_BARE_SOURCE_SPLIT", "MISSING_OPERATOR_EVIDENCE",
                   "RELATIVE_FRAME_MISMATCH", "QUANTIFIER_ROLE_NOT_BOUND"))
REVIEWS = TYPE | OPEN | SCOPE
DEFAULT_WEIGHTS = {
    "lexical": 0.35, "syntax": 0.52, "predicate": 0.25, "roles": 1.25, "scope": 1.15,
    "evidence": 0.85, "context": 0.40, "open": 1.2, "prior": 3.1, "local": 1.0,
    "unknown": 0.6,
}
MIN_SCORE = -0.20
MIN_MARGIN = 0.18


@dataclass(frozen=True, slots=True)
class Feature:
    name: str
    path: tuple
    value: float | None
    state: str
    contract: str
    source_ids: tuple = ()
    normalizer: float = 1.


def evidence_issue(code):
    return code.startswith("MISSING_") and code.endswith(("EVIDENCE", "WITNESS"))


def hard_issue(code):
    return code in HARD or code.startswith("MALFORMED_")


def walk(graph, path=()):
    if not isinstance(graph, dict):
        return
    yield path, graph
    for index, child in enumerate(graph.get("args", ())):
        yield from walk(child, (*path, "args", index))
    for role, child in graph.get("roles", {}).items():
        yield from walk(child, (*path, "roles", role))


def measure(row, assessment, local=None, normalized=True, trace=False):
    """One independent derivation. Repeated witnesses do not buy additional votes."""
    issues = assessment.issues
    hard = tuple(issue.code for issue in issues if hard_issue(issue.code))
    if hard:
        return {}, (), hard, False
    graph = row["graph"]
    nodes = tuple(walk(graph))
    count = max(1, len(nodes))
    slots = max(1, sum(len(node.get("roles", ())) + len(node.get("missing_roles", ()))
                       for _, node in nodes))
    refs = tuple(sorted(set(row.get("evidence", ()))))
    rows = [Feature("prior", (), tanh(float(row["score"]) / (4 * count if normalized else 4)),
                    "observed", "inherited-ranking", ())]
    scopes = 0
    slots_seen = 0
    for path, node in nodes:
        kind = node.get("kind")
        if kind == "event":
            rows.append(Feature("predicate", path, .6, "supported", node["predicate"]))
            slots_seen += len(node.get("roles", {}))
        elif kind == "operator":
            scopes += 1
        elif kind in {"entity", "variable"}:
            actual = node.get("type")
            lexical = None if actual in {None, "any", "unknown", "entity"} else .45
            rows.append(Feature("lexical", path, lexical, "unknown" if lexical is None else "typed",
                                node.get("sense") or "declared-type"))
    if graph.get("kind") in {"event", "operator"}:
        rows.append(Feature("roles", (), .4 * slots_seen, "bound", "local-bindings"))
    if scopes:
        rows.append(Feature("scope", (), scopes * .25, "present", "operator-shape"))
    style = row.get("construction")
    if style in {"passive", "disposal", "source-disposal", "double-object", "dative", "pivotal", "complement"}:
        rows.append(Feature("syntax", (), .55, "overt", style))
    if any(item.startswith(("T:unbound", "T:surname-name-hypothesis")) for item in refs):
        rows.append(Feature("context", (), -0.55, "assumed", "unbound-context",
                            tuple(item for item in refs if item.startswith(("T:unbound", "T:surname-name")))))
    if row.get("uncertain"):
        rows.append(Feature("context", (), -.22, "uncertain", "inherited-choice"))
    # One issue per path and code. Evidence scope is never inferred from quantity.
    for path, code in sorted({(issue.path, issue.code) for issue in issues}, key=repr):
        category = ("scope" if code in SCOPE else "roles" if code in TYPE else
                    "open" if code in OPEN else "evidence" if evidence_issue(code) else "unknown")
        rows.append(Feature(category, path, -1.0, "missing" if code in OPEN or evidence_issue(code)
                            else "conflicting" if category != "unknown" else "unreviewed", code))
    if local is not None:
        rows.append(Feature("local", (), max(-2., min(2., float(local))), "computed", "upstream-span-valuation"))
    else:
        rows.append(Feature("local", (), None, "unmeasured", "upstream-span-valuation"))
    denominators = {"lexical": count if normalized else 1, "predicate": count if normalized else 1,
                    "roles": slots if normalized else 1, "evidence": count if normalized else 1,
                    "scope": max(1, scopes) if normalized else 1, "open": slots if normalized else 1,
                    "unknown": count if normalized else 1}
    measures = {}
    for feature in rows:
        if feature.value is not None:
            measures[feature.name] = measures.get(feature.name, 0.) + feature.value / denominators.get(feature.name, 1)
    shape = bool(graph.get("kind") in {"event", "operator"}
                 and not any(issue.code in OPEN for issue in issues))
    factors = tuple(replace(feature, normalizer=denominators.get(feature.name, 1.))
                    for feature in rows) if trace else ()
    return measures, factors, hard, shape


def valid_weights(weights):
    if set(weights) != set(DEFAULT_WEIGHTS):
        raise ValueError("weight identities must match the frozen feature registry")
    if any(not isinstance(v, (int, float)) or not isfinite(v) or not 0 <= v <= 24 for v in weights.values()):
        raise ValueError("weights must be bounded, finite and non-negative")
    return dict(weights)


def score(weights, measures):
    return sum(weights[name] * value for name, value in measures.items())


def identity(graph):
    return sha256(canonical(graph).encode()).hexdigest()[:32]


def choose(ranked, strict_status, strict_graph, *, limited, min_margin=MIN_MARGIN, min_score=MIN_SCORE):
    best = ranked[0] if ranked else None
    gap = best["score"] - ranked[1]["score"] if len(ranked) > 1 else None
    proven = best is not None and strict_status == "RESOLVED" and best["graph"] == strict_graph
    ambiguous = gap is not None and gap < min_margin
    complete = bool(best and best["complete"])
    usable = bool(proven or best and complete and best["score"] >= min_score and not ambiguous)
    status = ("PROVEN" if proven else ("PARTIAL" if limited else "UNKNOWN") if best is None else "AMBIGUOUS" if ambiguous else
              "PREFERRED" if usable else "PARTIAL")
    return {"status": status, "accepted": usable, "margin": gap, "search_limited": limited,
            "proof": strict_status, "shape": "complete" if complete else "partial" if best else "unknown",
            "reliability": None, "reliability_reason": "NO_INDEPENDENT_PROBABILITY_ESTIMATE",
            "use_permissions": {"conversation_hypotheses": best is not None, "verified_world": False,
                                "external_actions": False}}
