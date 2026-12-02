"""Codex, 2026-12-02. Deterministic request-level derivation records."""
from hashlib import sha256
from json import dumps


def stable(value):
    return dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def derive(text, rows, validations, coverage, status, reason):
    steps = {}

    def step(rule, premises, value, evidence=()):
        record = {"rule": rule, "premises": list(premises),
                  "conclusion": value, "evidence": sorted(set(evidence))}
        identity = sha256(stable(record).encode("utf-8")).hexdigest()[:24]
        steps[identity] = record
        return identity

    input_id = step("normalized_input", (), {"span": [0, len(text)], "text": text})
    validator_ids = []
    for row, validation in zip(rows, validations):
        parents = [step("route_proposal", (input_id,), {"route": arm,
                          "derivation": derivation}, derivation.get("evidence", ()))
                   for derivation in row.get("derivations", ())
                   for arm in (derivation.get("route"),)]
        if not parents:
            parents = [input_id]
        expanded = step("semantic_composition", parents, {
            "graph": row["graph"], "routes": row["routes"], "construction": row["construction"],
            "forest_id": row.get("forest_id"),
        }, row["evidence"])
        validator_ids.append(step("independent_validation", (expanded,), validation.as_dict()))
    coverage_id = step("generation_and_search_accounting", (input_id,), coverage.record())
    root = step("proof_aware_decision", (coverage_id, *validator_ids),
                {"status": status, "reason": reason})
    return {"root": root, "steps": steps}
