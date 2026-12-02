"""Explicit SC02 exact-text retrieval control, independent of V2 interpretation.

Codex, 2026-12-02. Exact retrieval is measured as source availability, never as
a semantic gold match. On retained novel input the expected hit rate is zero.
"""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
import json
import sqlite3

from freeze import CandidatePool, digest, file_sha, read_lines, source_files


def run(project, directory, overlap, output):
    pool = CandidatePool(source_files(project / "build"))
    pool.load_prior_overlap()
    scopes = ("main_dev", "main_holdout", "extended_dev", "extended_holdout")
    recheck = json.loads(overlap.read_text(encoding="utf-8-sig"))["splits"] if overlap else {}
    results = {}
    for key in scopes:
        result = Counter()
        eligible = recheck.get(key, {})
        permitted = set(eligible.get("allowed_ids", ()))
        turn_work = eligible.get("allowed_session_turns", {})
        for row in read_lines(directory / f"{key}.input.jsonl"):
            result["units"] += 1
            exact = [i for i, text in enumerate(row["turns"]) if digest(text) in pool.active_sha]
            result["exact_hits"] += len(exact)
            result["units_with_exact_match"] += bool(exact)
            if not recheck or row["id"] in permitted:
                result["retained_units"] += 1
                positions = set(turn_work.get(row["id"], range(len(row["turns"]))))
                result["retained_novel_turns"] += len(positions)
                result["retained_exact_hits"] += len(set(exact) & positions)
        results[key] = dict(result)
    # The active sentence hashes are independently populated by source receipts.
    # Validate retrieval directly using known exact text where the parent preserves it.
    with sqlite3.connect(pool.paths["prior"].as_uri() + "?mode=ro", uri=True) as db:
        rows = db.execute("SELECT body FROM knowledge WHERE source='GCDT' AND kind='DISCOURSE_EDU' ORDER BY id LIMIT 64")
        positive_pool = [json.loads(row[0])["semantic_payload"]["text"] for row in rows]
    observed = {"source": "frozen SC02", "arm": "EXACT_MATCH_CONTEXT_ONLY",
                "meaning_accuracy": "NA (retrieval contact, no graph computation)",
                "exact_index_active_digests": len(pool.active_sha), "exact_index_sha256":
                digest("\n".join(sorted(pool.active_sha))), "known_positive_controls":
                {"tested": len(positive_pool), "matched": sum(digest(text) in pool.active_sha for text in positive_pool)},
                "results": results,
                "holdout_overlap_audit_sha256": file_sha(overlap) if overlap else None}
    with output.open("x", encoding="utf-8") as handle:
        json.dump(observed, handle, ensure_ascii=False, indent=2)
    return observed


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--overlap", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.project, args.directory, args.overlap, args.out), ensure_ascii=False))
