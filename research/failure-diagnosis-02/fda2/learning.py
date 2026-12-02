"""Codex, 2026-12-02. Diagnostic role-dataset and exact learner adapters."""
from collections import defaultdict
from contextlib import contextmanager
from dataclasses import dataclass


@dataclass(frozen=True)
class Target:
    predicate: str
    anchor: tuple
    construction: str
    route: str
    lane: str
    roles: dict

    def selects(self, data):
        return (data["predicate"], tuple(data["anchor"]), data["construction"], data["route"], data["lane"]) == (
            self.predicate, self.anchor, self.construction, self.route, self.lane)


def role_rows(record):
    return [item["data"] for item in record["training"]["local"]
            if item["event"] == "constraints" and item["code"] == "AFTER_CONSTRAINT_FILTER"]


def exact_roles(data, target):
    return {
        role: {row["id"] for row in data["domains"].get(role, ())
               if row["graph"].get("name") == name and tuple(row["span"] or ()) == span}
        for role, (name, span) in target.roles.items()
    }


def select_target(label, rows, text, expectation):
    """Select a real observed frame/layout with unambiguous overt reference spans."""
    from tools.train_local import event_refs
    native = defaultdict(dict)
    for ref in label.get("local_labels", ()):
        if ref.get("kind") == "role":
            native[(ref["predicate"], tuple(ref["anchor"]))][ref["role"]] = (
                ref["references"][0]["name"], tuple(ref["span"]))
    legacy = defaultdict(list)
    if len(label["references"]) == 1:
        for event in event_refs(label["references"][0]):
            legacy[event["predicate"]].append(event)
    anchors = defaultdict(set)
    for row in rows:
        anchors[row["predicate"]].add(tuple(row["anchor"]))
    proposals = []
    for row in rows:
        frame = row["predicate"]
        anchor = tuple(row["anchor"])
        roles = native.get((frame, anchor), {}).copy()
        if not roles and len(anchors[frame]) == len(legacy[frame]) == 1:
            for role, name in legacy[frame][0]["roles"].items():
                if frame == "see" and role == "agent":
                    role = "experiencer"
                if not isinstance(name, str) or not name or text.count(name) != 1:
                    continue
                start = text.index(name)
                roles[role] = (name, (start, start + len(name)))
        # Preserve the original finite scope. Partial labels are allowed only
        # when all overt targets selected here belong to real declared slots.
        if not roles or roles.keys() - row["domains"].keys():
            continue
        if any(text[slice(*span)] != name or (span[0] < anchor[1] and anchor[0] < span[1])
               for name, span in roles.values()):
            continue
        ordered = sorted(span for _, span in roles.values())
        if any(a[1] > b[0] for a, b in zip(ordered, ordered[1:])):
            continue
        target = Target(frame, anchor, row["construction"], row["route"], row["lane"], roles)
        matches = exact_roles(row, target)
        missing = sum(not options for options in matches.values())
        if expectation == "missing" and not missing or expectation == "normal" and missing:
            continue
        proposals.append((-len(roles), missing, target, row))
    if not proposals:
        return None
    _, _, target, row = min(proposals, key=lambda cell: cell[:2])
    return target, row


def normalized_text(raw):
    from scvc02.engine import SPAN_TRANSLATION
    return "".join(c for c in raw if not c.isspace()).translate(SPAN_TRANSLATION)


def teacher_nominal(role, name):
    from scvc02.engine import Nominal, entity
    # Probe uses a type consistent with the selection contract. This typed
    # witness is explicit teacher input, not a native semantic-type label.
    typ = next((t for t in role.types if t not in {"proposition", "event"}), None)
    if role.types and typ is None:
        return None
    nom = Nominal(entity(name, typ or "entity"), 1., ("T:FDA02:ROLE_PRECONDITION",), True)
    return nom if role.accepts(nom.graph) else None


@contextmanager
def force_precondition(engine, target, inserted):
    """Present a typed overt nominal before the actual structural role filter."""
    from solver01.constraints import RoleChoice

    class TeacherPremise:
        def _solve_roles(self, frame, domains, construction, polarity, anchor):
            metadata = {"route": self.route, "lane": self.lane, "predicate": frame.key,
                        "anchor": anchor, "construction": construction}
            if target.selects(metadata):
                domains = dict(domains)
                for index, rows in tuple(domains.items()):
                    role = frame.roles[index]
                    if role.name not in target.roles:
                        continue
                    name, span = target.roles[role.name]
                    if self.text[slice(*span)] != name or any(
                            choice.span == span and choice.graph.get("name") == name for choice in rows):
                        continue
                    nominal = teacher_nominal(role, name)
                    if nominal is not None:
                        domains[index] = (*rows, RoleChoice(nominal, span))
                        inserted.append((role.name, span, nominal.graph))
            return super()._solve_roles(frame, domains, construction, polarity, anchor)

    previous = {name: getattr(engine, name) for name in ("fda_work_type", "recovery_type")}
    try:
        for name, base in previous.items():
            setattr(engine, name, type("FDA02TeacherPremise", (TeacherPremise, base), {}))
        yield
    finally:
        for name, base in previous.items():
            setattr(engine, name, base)


def inject_local_candidate(engine, data, target, *, wrong=False):
    """Make a separate labelled training domain. The parser never consumes it."""
    from sl01.features import role_features
    from sl01.objectives import dot
    from sl01.params import canonical_digest
    from solver02.search import WEIGHTS, lexical_grade, role_grade
    frame = engine.frame_contract(target.predicate)
    if frame is None:
        return data, []
    domains = {k: list(v) for k, v in data["domains"].items()}
    existing = exact_roles(data, target)
    inserted = []
    for role in frame.roles:
        if role.name not in target.roles or existing[role.name]:
            continue
        name, span = target.roles[role.name]
        if wrong:
            name = next((value for key, (value, _) in target.roles.items() if key != role.name and value != name),
                        name + "甲")
        nominal = teacher_nominal(role, name)
        if nominal is None:
            continue
        grade = role_grade(role, nominal.graph)[1]
        lex = lexical_grade(nominal)
        features = role_features(frame, role, nominal.graph, grade, lex,
                                 source=engine.verified_source(frame, nominal.graph))
        offset = WEIGHTS["role"] * grade + WEIGHTS["lexical"] * lex
        row = {"graph": nominal.graph, "span": span, "features": features, "offset": offset}
        ident = canonical_digest(row)
        domains[role.name].append({"id": ident, "score": offset + dot(features, engine.learned), **row})
        inserted.append((role.name, ident))
    return {**data, "domains": domains}, inserted


def objective(data, target, weights):
    """One certified role subforest, plus the finite flat-choice loss guard."""
    from sl01.role_forest import UnfactorableRoleForest, compile_role_forest
    from sl02.local_training import LocalChoice, nll
    matches = exact_roles(data, target)
    flat = {
        role: nll([LocalChoice(row["id"], row["features"], row["id"] in ids, row["offset"])
                   for row in data["domains"].get(role, ())], weights)
        for role, ids in matches.items()
    }
    if any(not assigned for assigned in matches.values()):
        return {"status": "NO_GOLD_IN_DOMAIN", "loss": None, "gradient": {}, "flat": flat,
                "forest_invocations": []}
    try:
        forest = compile_role_forest(data["domains"], predicate=target.predicate, anchor=target.anchor,
                                     construction=target.construction, labels=matches,
                                     max_states=2500, max_edges=8000)
    except UnfactorableRoleForest as exc:
        return {"status": "UNFACTORABLE", "loss": None, "gradient": {}, "reason": str(exc), "flat": flat,
                "forest_invocations": ["compile_role_forest"]}
    result = forest.evaluate_nll(weights)
    return {"loss": None, **result, "flat": flat, "forest_nodes": len(forest.forest),
            "forest_invocations": ["compile_role_forest", "evaluate_nll"]}
