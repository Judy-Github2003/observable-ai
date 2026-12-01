"""Fixed-stratum examination and intervention design. Codex, 2026-12-01."""

from collections import Counter, defaultdict
import hashlib

from .reference import Reference, sememe_paths, stable


SEED = "NLP-KNOWLEDGE-01/EXAM-1"
# Each tuple declares DEV and held-out caps before either set is generated.
DESIGN = {
    "single_sense": ("SEEN_FACT_RETENTION", 4, 12),
    "synset_members": ("SEEN_FACT_RETENTION", 4, 12),
    "sememe_tree": ("SEEN_FACT_RETENTION", 4, 12),
    "two_relation_steps": ("NOVEL_QUERY_COMPOSITION", 4, 12),
    "nested_sememe_path": ("NOVEL_QUERY_COMPOSITION", 4, 12),
    "polysemy": ("POLYSEMY_AMBIGUITY", 4, 12),
    "withheld_form": ("WITHHELD_FACT", 4, 12),
    "withheld_id": ("WITHHELD_FACT", 4, 12),
    "exact_ili": ("CROSSWALK", 3, 10),
    "spelling_candidate": ("CROSSWALK", 3, 10),
    "same_spelling_identity": ("CROSSWALK", 3, 10),
    "unknown_alignment": ("CROSSWALK", 2, 8),
    "observed_direction": ("RELATION_DIRECTION", 4, 12),
    "unsupported_inverse": ("RELATION_DIRECTION", 4, 12),
    "typed_sememe_edge": ("SEMEME_PATH", 4, 12),
    "unsupported_sememe_role": ("SEMEME_PATH", 3, 10),
}
CRITICAL = {
    "same_spelling_identity", "unsupported_inverse", "withheld_form", "withheld_id",
    "unknown_alignment", "spelling_candidate", "unsupported_sememe_role", "polysemy",
}


def query(operation, **args):
    return {"type": operation, **args}


def rank(value, namespace):
    return hashlib.sha256(stable([SEED, namespace, value])).hexdigest()


def allowed_queries(reference, outside, forbidden):
    """Enumerate actual eligible queries, keeping fixed quotas separate from eligibility."""
    pools = defaultdict(dict)

    def offer(name, q, wanted):
        value = reference.answer(q)
        key = stable(q)
        if value[0] in wanted and key not in forbidden:
            pools[name][key] = (q, value)

    for (source, form), senses in reference.senses.items():
        if len(senses) == 1:
            offer("single_sense", query("LIST_SENSES", source_id=source, surface_form=form),
                  {"ACCEPTED"})
        elif len(senses) > 1:
            offer("polysemy", query("LIST_SENSES", source_id=source, surface_form=form),
                  {"AMBIGUOUS"})
    for synset, senses in reference.members.items():
        if len(senses) > 1:
            offer("synset_members", query("GET_SYNSET_MEMBERS", synset_id=synset), {"ACCEPTED"})
    for sense_id, tree in reference.trees.items():
        offer("sememe_tree", query("GET_SEMEME_TREE", sense_id=sense_id), {"ACCEPTED"})
        observed = {roles for roles, _ in sememe_paths(tree)}
        for roles in sorted(observed):
            params = dict(sense_id=sense_id, edge_roles=list(roles))
            if len(roles) == 1:
                offer("typed_sememe_edge", query("GET_SEMEME_PATH", **params), {"ACCEPTED"})
            if len(roles) > 1:
                offer("nested_sememe_path", query("GET_SEMEME_PATH", **params), {"ACCEPTED"})
                reverse = tuple(reversed(roles))
                if reverse != roles and reverse not in observed:
                    offer("unsupported_sememe_role",
                          query("GET_SEMEME_PATH", sense_id=sense_id, edge_roles=list(reverse)), {"UNKNOWN"})
        if observed:
            # Rename one observed step to a role actually absent in this source tree.
            controls = [role for role in ("agent", "patient", "domain", "location", "host")
                        if (role,) not in observed]
            if controls:
                offer("unsupported_sememe_role",
                      query("GET_SEMEME_PATH", sense_id=sense_id, edge_roles=[controls[0]]), {"UNKNOWN"})

    from_node = defaultdict(set)
    for start, relation in reference.outgoing:
        from_node[start].add(relation)
    for (start, relation), edges in reference.outgoing.items():
        offer("observed_direction", query("GET_RELATIONS", start_id=start, relation=relation), {"ACCEPTED"})
        for _, target in edges:
            offer("unsupported_inverse", query("GET_RELATIONS", start_id=target, relation=relation), {"UNKNOWN"})
            for second in sorted(from_node[target]):
                if any(final not in {start, target}
                       for _, final in reference.outgoing[(target, second)]):
                    offer("two_relation_steps", query("TRACE_RELATION_PATH", start_id=start,
                                                      relation_sequence=[relation, second]), {"ACCEPTED"})

    for pair, candidates in reference.mappings.items():
        q = query("CROSSWALK", source_identity_a=pair[0], source_identity_b=pair[1])
        if any(row.get("attributes", {}).get("match_method") == "EXACT_UNIQUE_ILI" for row in candidates):
            offer("exact_ili", q, {"ACCEPTED"})
            offer("unknown_alignment",
                  query("CROSSWALK", source_identity_a=pair[1], source_identity_b=pair[0]), {"UNKNOWN"})
        if any(row.get("attributes", {}).get("match_method") == "SHARED_SPELLING" for row in candidates):
            offer("spelling_candidate", q, {"UNKNOWN", "AMBIGUOUS"})
            offer("same_spelling_identity", {**q, "type": "IS_IDENTITY_SUPPORTED"},
                  {"UNKNOWN", "AMBIGUOUS"})

    for source, form in outside.senses:
        if (source, form) not in reference.senses:
            offer("withheld_form", query("LIST_SENSES", source_id=source, surface_form=form), {"UNKNOWN"})
    for sense in outside.trees:
        if sense not in reference.items:
            offer("withheld_id", query("GET_SEMEME_TREE", sense_id=sense), {"UNKNOWN"})
    for synset in outside.members:
        if synset not in reference.items:
            offer("withheld_id", query("GET_SYNSET_MEMBERS", synset_id=synset), {"UNKNOWN"})
    return pools


def case(name, ordinal, split, q, answer, *, critical=False, records=None):
    known = records or {}
    sources = {q["source_id"]} if "source_id" in q else set()
    sources.update(known[value]["source_identity"]["source_id"] for value in q.values()
                   if isinstance(value, str) and value in known)
    return {
        "case_id": "NLPK-" + rank(q, "case")[:24], "family": name, "query": q,
        "expected_status": answer[0], "expected": answer[1], "split": split,
        "source_ids": sorted(sources), "critical_control": critical,
        "notes": ordinal,
    }


def select(train, withheld, split, forbidden):
    pools = allowed_queries(train, withheld, forbidden)
    cases = []
    counts = {}
    for name, (family, dev_cap, heldout_cap) in DESIGN.items():
        cap = dev_cap if split == "DEV" else heldout_cap
        eligible = pools[name]
        ordered = sorted(eligible.values(), key=lambda entry: rank(entry[0], split + "/" + name))
        quota = 0
        for q, expected in ordered:
            key = stable(q)
            if key in forbidden:
                continue
            forbidden.add(key)
            origins = train.items if not name.startswith("withheld_") else withheld.items
            cases.append(case(family, name, split, q, expected,
                              critical=name in CRITICAL, records=origins))
            quota += 1
            if quota == cap:
                break
        counts[name] = {"eligible_before_intrasplit_dedup": len(eligible), "target": cap, "selected": quota}
    cases.sort(key=lambda row: rank(row["case_id"], "request-order"))
    return cases, counts


def affected_by(rows, revoked):
    """Compute the finite dependency closure independently of the student."""
    affected = {revoked}
    while True:
        later = {row["knowledge_id"] for row in rows
                 if set(row.get("dependencies", [])) & affected and row["knowledge_id"] not in affected}
        if not later:
            return sorted(affected)
        affected.update(later)


def intervention(train, train_rows):
    """Choose a COW synset with actual dependent evidence and a disjoint witness."""
    candidates = {start: relation for start, relation in sorted(train.outgoing)
                  if start in train.members and start in train.items}
    for synset in sorted(candidates, key=lambda item: rank(item, "revocation")):
        affected = affected_by(train_rows, synset)
        if len(affected) < 2:
            continue
        after = Reference([row for row in train_rows if row["knowledge_id"] not in affected])
        witnesses = [sense for sense in train.trees if sense not in affected]
        if not witnesses:
            continue
        (witness,) = sorted(witnesses, key=lambda sense: rank(sense, "witness"))[:1]
        probes = [
            query("GET_SYNSET_MEMBERS", synset_id=synset),
            query("GET_RELATIONS", start_id=synset, relation=candidates[synset]),
            query("GET_SEMEME_TREE", sense_id=witness),
        ]
        if not all(train.answer(q)[0] == "ACCEPTED" for q in probes):
            continue
        if [after.answer(q)[0] for q in probes] != ["UNKNOWN", "UNKNOWN", "ACCEPTED"]:
            continue
        phases = {}
        for label, reference in (("BASELINE", train), ("REVOKED", after), ("RESTORED", train)):
            phases[label] = [case("REVOCATION", label, "HELDOUT", q, reference.answer(q),
                                  critical=label == "REVOKED" and pos < 2, records=train.items)
                             for pos, q in enumerate(probes)]
        return {"revoke_item_id": synset, "affected_item_count": len(affected)}, phases

    # If the directed source stratum is empty, still test actual sense dependency loss.
    for synset in sorted(train.members, key=lambda item: rank(item, "revocation-fallback")):
        affected = affected_by(train_rows, synset)
        witnesses = [sense for sense in train.trees if sense not in affected]
        if len(affected) < 2 or not witnesses:
            continue
        (witness,) = sorted(witnesses, key=lambda sense: rank(sense, "witness"))[:1]
        probe = query("GET_SYNSET_MEMBERS", synset_id=synset)
        control = query("GET_SEMEME_TREE", sense_id=witness)
        after = Reference([row for row in train_rows if row["knowledge_id"] not in affected])
        if after.answer(probe) != ("UNKNOWN", None) or after.answer(control) != train.answer(control):
            continue
        return {"revoke_item_id": synset, "affected_item_count": len(affected),
                "limitation": "COW membership exercised without a connected outgoing relation"}, {
                    label: [case("REVOCATION", label, "HELDOUT", q, referee.answer(q),
                                 critical=label == "REVOKED" and index == 0, records=train.items)
                            for index, q in enumerate((probe, control))]
                    for label, referee in (("BASELINE", train), ("REVOKED", after), ("RESTORED", train))
                }
    return {"status": "BLOCKED", "reason": "No dependent COW item and disjoint witness"}, {}


def lesson_queries(value):
    """Collect typed case objects explicitly shown in a lesson."""
    if isinstance(value, dict):
        if value.get("type") in {
            "LIST_SENSES", "GET_SYNSET_MEMBERS", "GET_RELATIONS", "TRACE_RELATION_PATH",
            "GET_SEMEME_TREE", "GET_SEMEME_PATH", "CROSSWALK", "IS_IDENTITY_SUPPORTED",
        }:
            yield stable(value)
        for child in value.values():
            yield from lesson_queries(child)
    elif isinstance(value, list):
        for child in value:
            yield from lesson_queries(child)


def make(cohort, lessons=None):
    partition = defaultdict(list)
    for row in cohort["items"]:
        partition[row["split"]].append(row["item"])
    train_rows = partition["TRAIN"]
    train = Reference(train_rows)
    forbidden = set(lesson_queries(lessons))
    dev, dev_quota = select(train, Reference(partition["DEV"]), "DEV", forbidden)
    heldout, heldout_quota = select(train, Reference(partition["HELDOUT"]), "HELDOUT", forbidden)
    plan, revocation = intervention(train, train_rows)
    return dev, heldout, plan, revocation, {"DEV": dev_quota, "HELDOUT": heldout_quota}
