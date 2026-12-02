"""Codex, 2026-12-02. Cross-index independent reference reviews and difficulty observations."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from gzip import open as gz
from hashlib import file_digest
import json
from pathlib import Path


def sha(path):
    with path.open("rb") as handle:
        return file_digest(handle, "sha256").hexdigest()


def rows(path):
    with (gz if path.suffix == ".gz" else open)(path, "rt", encoding="utf-8-sig") as handle:
        yield from map(json.loads, handle)


def run(build, evidence, local):
    root = build / "failure-diagnosis-03/private"
    a = root / "reference/PRIMARY.private.jsonl"
    b = root / "reference-secondary/ADJUDICATIONS.private.jsonl"
    primary = {row["case_id"]: row for row in rows(a)}
    secondary = {row["id"]: row for row in rows(b)}
    if primary.keys() != secondary.keys() or len(primary) != 100:
        raise ValueError("blind review membership differs")
    if (json.loads((evidence / "REFERENCE_PRIMARY.json").read_bytes())["panel_sha256"] !=
            json.loads((evidence / "REFERENCE_SECONDARY.json").read_bytes())["panel_sha256"]):
        raise ValueError("independent review input pins differ")
    archived = {}
    for file in sorted((build / "failure-diagnosis-02/private/census/capability-v1").glob("E3-?.jsonl.gz")):
        for row in rows(file):
            if row["id"] in primary:
                archived[row["id"]] = row
    if archived.keys() != primary.keys():
        raise ValueError("difficulty witnesses lack archived performance context")
    status = Counter()
    level = defaultdict(Counter)
    with gz(local, "xt", encoding="utf8") as sink:
        for key, a in primary.items():
            b = secondary[key]
            hist = archived[key]
            observed = hist["turns"][-1]
            difficulty = a["difficulty"] | {
                "actual_search_context": "FDA02 E3 B2048 beam16; joined after the reviewer files were closed",
                "budget": 2048, "observed_search_limit": bool(observed.get("search_limited")),
                "actual_last_turn_work": observed.get("budget"),
                "generated_trace_bound": None if observed.get("generated") is None else len(observed["generated"]),
                "retained_trace_bound": len(observed["retained"]),
                "trace_cap_reached": bool(hist["dropped"]),
            }
            status[a["certainty"] + "/" + b["verdict"]] += 1
            level[a["level"]][b["verdict"]] += 1
            sink.write(json.dumps({"id": key, "A": a, "B": b, "certificate": difficulty},
                                  ensure_ascii=False, separators=(",", ":")) + "\n")
    data = {"method": "two blind reviews, procedural cue audit A and independent case-by-case model review B",
            "status": "MODEL_ADJUDICATED_NOT_HUMAN", "counts": status, "n": 100, "high_risk": 80,
            "low_risk": 20, "by_level": {str(k): v for k, v in level.items()},
            "private_index_sha256": sha(local), "historical_scoring_changed": 0,
            "certificate_scope": "reference AST and observed request bounds, no proof of global minima"}
    (evidence / "REFERENCE_RECONCILIATION.json").write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n",
                                                          encoding="utf8")
    print(json.dumps(status))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    for item in ("build", "evidence", "local"):
        p.add_argument("--" + item, type=Path, required=True)
    a = p.parse_args()
    run(a.build, a.evidence, a.local)
