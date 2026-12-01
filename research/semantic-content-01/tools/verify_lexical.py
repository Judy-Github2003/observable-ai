"""Verify the actual lexical release, signed source IDs and chart use. Codex, 2026-12-01."""
from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT.with_name("semantic-foundation-01"))]
from sco.lexical import Lexicon, class_identity, file_sha, typed_category
from sfo.inject import EM01_MEMORY_SHA256, load_native
from sfo.runtime import Session


def read(path):
    return json.loads(path.read_bytes())


def retire_reverse_controls(bank, old_exam_dir):
    failures = read(old_exam_dir / "FAILURES_D.json")
    examples = {item["case_id"]: item["query"] for item in read(old_exam_dir / "exam-frozen" / "questions.json")}
    index = {item["knowledge_id"]: item["source_identity"]["native_record_id"]
             for item in read(old_exam_dir / "static_train.json")}
    rows = []
    for failure in failures:
        value = examples[failure["case_id"]]
        left, right = index[value["source_identity_a"]], index[value["source_identity_b"]]
        forward, reverse = bank.align_ili(right, left), bank.align_ili(left, right)
        if (forward["status"], reverse["status"]) != ("RESOLVED", "QUARANTINED"):
            raise ValueError("historically erroneous reverse ILI query changed authority")
        rows.append({"case_id": failure["case_id"], "forward": forward["status"], "reverse": reverse["status"]})
    if len(rows) != 8:
        raise ValueError("missing preserved reverse ILI test")
    return rows


def contract_sweep(bank, schema=None):
    checks = Counter()
    query = "SELECT native_id FROM senses ORDER BY native_id"
    for row in bank.db.execute(query):
        identity = class_identity(row[0])
        item = bank.by_id(identity)
        desc = item.describe()
        if (item.CLASS_ID != identity or desc["class_id"] != identity
                or len(desc["source_lineage"]) != 3 or not desc["evidence_ids"]):
            raise ValueError("lexical Class contract failed: " + identity)
        checks["materialized_and_executed_classes"] += 1
        if schema is not None:
            schema.validate(desc)
            checks["draft_2020_12_schema_validated"] += 1
        if desc["definition"]:
            checks["native_definition_present"] += 1
        if typed_category(item.TYPE_PROOFS):
            checks["typed_np_projection"] += 1
            if not item.analyze((0, len(item.LEMMA)), item.LEMMA):
                raise ValueError("expected candidate type to reach actual Class method")
    return dict(checks)


def add_bank(session, bank):
    base = session.lexicon.lattice

    def combined(text):
        inherited = tuple(base(text))
        occupied = {(edge.start, edge.end) for edge in inherited if edge.category == "NP"}
        return (*inherited, *bank.lattice(text, session.chart, blocked=occupied))

    session.lexicon.lattice = combined
    return session


def authored_cases(bank2, bank3, chart):
    cases = (
        ("艺术家看见鸽子。", {"experiencer": "艺术家", "theme": "鸽子"}),
        ("作家拿走了夹克。", {"actor": "作家", "theme": "夹克"}),
        ("工程师打开了窗帘。", {"actor": "工程师", "theme": "窗帘"}),
        ("渔民看见了船舶。", {"experiencer": "渔民", "theme": "船舶"}),
        ("秘书把雨衣给了法官。", {"giver": "秘书", "recipient": "法官", "theme": "雨衣"}),
        ("护士喜欢水果。", {"experiencer": "护士", "stimulus": "水果"}),
        ("司机买了电池。", None),
    )
    result = []
    for text, expected in cases:
        observations = []
        for bank in (bank2, bank3):
            session = add_bank(Session(native_root=chart), bank)
            value = session.analyze(text)
            roles = (value["semantic_ir"] or {}).get("roles")
            details = (value["semantic_ir"] or {}).get("role_details", {})
            observations.append({"status": value["status"], "roles": roles,
                                 "role_sense_classes": {key: row["sense_id"] for key, row in details.items()},
                                 "role_type_lineage": {key: row.get("type_evidence", []) for key, row in details.items()},
                                 "grammar_ids": value["trace"]["grammar_ids_used"],
                                 "model_calls": value["model_calls"]})
        before, after = observations
        if (before["status"] != "UNKNOWN" or expected != after["roles"]
                or (expected is not None and (after["status"] != "RESOLVED"
                    or len(after["role_sense_classes"]) != len(expected)
                    or any(not role.startswith("OA:SC01:CLASS:COW-1.1:") for role in after["role_sense_classes"].values())
                    or not all(after["role_type_lineage"].values())))):
            raise ValueError("chart control did not preserve its checked roles")
        result.append({"input": text, "expected_roles": expected, "BATCH-LEX-0002": before, "BATCH-LEX-0003": after,
                       "authorship": "Codex development intervention, synthetic sentences"})
    return result


def genuine_span_probe(banks, chart, treebank, treebank_sha):
    if file_sha(treebank) != treebank_sha:
        raise ValueError("actual Treebank input changed")
    rows = {}
    with treebank.open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            if row["split"] == "TEST" and row["source_refs"][0]["source_id"] == "UD-GSDSIMP":
                rows.setdefault(row["raw_text_sha256"], row)
    result = {}
    corpus = sorted(rows)[:32]
    for bank in banks:
        counts = Counter()
        statuses = Counter()
        for identity in corpus:
            row = rows[identity]
            spans = {(t["span"]["start"], t["span"]["end"]) for t in row["views"]["tokens"]
                     if t["node_kind"] == "word" and t["span"] is not None}
            session = add_bank(Session(native_root=chart), bank)
            response = session.analyze(row["raw_text"])
            trace = response["trace"]
            candidates = {(edge["span"][0], edge["span"][1]) for edge in trace["lexical"]
                          if (edge.get("sense_id") or "").startswith("OA:SC01:CLASS:COW-1.1:")}
            counts["native_spans"] += len(spans)
            counts["exact_cow_candidate_spans"] += len(spans & candidates)
            statuses[response["status"]] += 1
        result[bank.manifest["batch_id"]] = {"counts": dict(counts), "statuses": dict(statuses)}
    return {"official_dataset": "UD-GSDSimp/r2.19/TEST", "texts": len(corpus),
            "selection": "First 32 unique raw UTF-8 text SHAs in sort order, same SF01 probe method",
            "oracle_scope": "Native tokenizer spans; no semantic gold", "results": result}


def native_receipt(bank, memory_root):
    module = load_native(memory_root / "memory.py", EM01_MEMORY_SHA256, "_sc01_lexical_em01")
    asset = bank.native_asset(module)
    native = module.Release.compile(module.Manifest.of([(asset.ID, asset.VERSION)]),
                                    {(asset.ID, asset.VERSION): asset})
    tx = module.Invocation(native)
    absent = tx.call(asset.ID, "lookup", "无此源词語暫證")
    query = tx.call(asset.ID, "lookup", "苹果")
    identity = query["candidates"][0]["class_id"]
    found = tx.call(asset.ID, "by_class_id", identity)
    removed = module.Release.compile(native.manifest.without(asset.ID), {})
    try:
        module.Invocation(removed).call(asset.ID, "by_class_id", identity)
    except module.Missing:
        pass
    else:
        raise ValueError("revoked native cohort continued to execute")
    recovered = module.Invocation(native).call(asset.ID, "by_class_id", identity)
    if absent["status"] != "UNKNOWN" or query["status"] != "AMBIGUOUS" or found != recovered:
        raise ValueError("native lexical method contract changed")
    return {"engine": "EM01 Manifest/Release/Invocation", "active_release": native.identity,
            "revoked_release": removed.identity, "restored_release": native.identity,
            "complete_result_replayed": found == recovered, "public_trace_summary": [
                {k: row[k] for k in ("index", "kind", "owner")}
                for row in tx.trace],
            "model_calls": 0}


def main():
    parser = ArgumentParser(description=__doc__)
    for name in ("bank1", "bank2", "bank3", "chart", "em01", "treebank", "old", "out"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--treebank-sha", required=True)
    parser.add_argument("--validate-schema", action="store_true",
                        help="Use the installed jsonschema_rs validator for every materialized Class")
    args = parser.parse_args()
    schema = None
    if args.validate_schema:
        from jsonschema_rs import Draft202012Validator
        schema = Draft202012Validator(read(ROOT / "schemas" / "class_record.schema.json"))
    with (Lexicon.open(args.bank1) as first, Lexicon.open(args.bank2) as before,
          Lexicon.open(args.bank3) as after):
        native = {bank.manifest["batch_id"]: native_receipt(bank, args.em01)
                  for bank in (first, before, after)}
        receipt = {"contract_sweep": contract_sweep(after, schema),
                   "old_ili_controls": retire_reverse_controls(after, args.old),
                   "native": native[after.manifest["batch_id"]],
                   "native_batch_releases": native,
                   "development_chart_controls": authored_cases(before, after, args.chart),
                   "authentic_span_probe": genuine_span_probe((before, after), args.chart, args.treebank,
                                                              args.treebank_sha)}
    with args.out.open("x", encoding="utf-8", newline="\n") as file:
        file.write(json.dumps(receipt, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    print(json.dumps({k: v for k, v in receipt.items() if k not in ("development_chart_controls", "old_ili_controls",
                                                                 "native_batch_releases")},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
