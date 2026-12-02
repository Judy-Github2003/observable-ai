"""Continue validated SC02 batches and verify each publication in native Invocation.

Codex, 2026-12-02. Output includes aggregate receipts, never the source payload.
"""
from argparse import ArgumentParser
from contextlib import closing
from importlib import import_module
import json
from pathlib import Path
import sys

from .runtime import Student, inherited_paths, publish_prior, research_release
from .store import BUILD, CATEGORIES, MODULE, SCHEMA, InputProofs, activate, batch_receipt, connect, digest, read, write

TARGETS = {"LEXICAL": 200_000, "RELATION": 200_000, "PREDICATE": 100_000,
           "GRAMMAR": 100_000, "SENTENCE": 200_000, "EVENT_DISCOURSE": 150_000,
           "DIALOGUE": 50_000}
CODES = {"LEXICAL": "LEX", "RELATION": "REL", "PREDICATE": "PRED", "GRAMMAR": "GRAM",
         "SENTENCE": "SENT", "EVENT_DISCOURSE": "EVENT", "DIALOGUE": "DIALOGUE"}


def records(project, selectors, category):
    for selector in selectors:
        package, _, function = selector.partition(":")
        extractor = getattr(import_module(package), function)
        for row in extractor(project):
            if CATEGORIES.get(row["kind"]) == category:
                yield row


def publication(prior, db_path, batch):
    release = research_release(prior, db_path)
    try:
        student = Student(release)
        index = release.store.connection
        sample = index.execute("SELECT id FROM knowledge WHERE batch_id=? ORDER BY id LIMIT 7", (
            batch["batch_id"],)).fetchall()
        for row in sample:
            result = student.knowledge_by_id(row[0])
            assert result["result"]["record_id"] == row[0]
            assert result["result"]["evidence_ids"]
            assert any(r["kind"] == "method_result" for r in result["native_trace"])
        return release.receipt() | {"verified_sample_count": len(sample)}
    finally:
        release.store.connection.close()


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, required=True)
    cli.add_argument("--category", choices=TARGETS, required=True)
    cli.add_argument("--target", type=int, help="Total active target for this category")
    cli.add_argument("selectors", nargs="+")
    args = cli.parse_args()
    target = TARGETS[args.category] if args.target is None else args.target
    if not 1 <= target <= TARGETS[args.category] * 11 // 10:
        raise ValueError("category target outside the approved range")
    root = args.root.resolve()
    build = root / BUILD
    first = read(MODULE / "evidence/FIRST_BATCH.json")
    if not (first["total_distinct_assertions"] == 50_000 and first["exact_restore"]):
        raise ValueError("the first 50,000 did not pass their active Release checkpoint")
    sys.path.insert(0, str(root / "build/nlp-foundation-01/validation-deps"))
    sys.path.insert(0, str(MODULE))
    from jsonschema_rs import Draft202012Validator

    source_locks = InputProofs(root)
    validators = [Draft202012Validator(read(SCHEMA / f"{name}.schema.json"))
                  for name in ("semantic_knowledge_record", "production_batch")]
    db_path = build / "private/release.sqlite"
    prior = publish_prior(*inherited_paths(root))
    stream = iter(records(root, args.selectors, args.category))
    with closing(connect(db_path, read_only=False)) as db:
        receipts = batch_receipt(db)
        earlier = [r for r in receipts if r["category"] == args.category]
        total = sum(b["activated_count"] for b in earlier)
        sequence = 1 + len(earlier)
        while total < target:
            previous = digest(receipts)
            cap = min(target - total, 50_000)
            identity = f"SC02-{CODES[args.category]}-{sequence:04}"
            detail = activate(db, stream, identity, args.category, cap, *validators, source_locks, previous)
            if detail is None:
                break
            receipt = publication(prior, db_path, detail)
            write(build / "operations" / f"{identity}.publication.json", receipt)
            total += detail["activated_count"]
            receipts.append(detail)
            sequence += 1
            print(json.dumps({"event": "active_release_checkpoint", "batch": identity,
                              "total": receipt["active_new_records"], "counts": receipt["active_new_by_category"],
                              "release": receipt["release_id"]}), flush=True)
            if detail["activated_count"] < cap:
                break
    print(json.dumps({"event": "category_complete", "category": args.category, "actual": total, "target": target}))


if __name__ == "__main__":
    main()
