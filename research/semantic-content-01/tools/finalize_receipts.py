"""Aggregate receipts for the production batches. Codex, 2026-12-01."""
import ast
from pathlib import Path
import sys

from inventory import digest, load, write

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "evidence"


def build():
    from jsonschema_rs import Draft202012Validator

    real = load(EVIDENCE / "REAL_INPUT_RESULTS.json")
    receipt = real["release"]
    write(EVIDENCE / "STUDENT_RELEASE.json", receipt)
    seq = load(EVIDENCE / "TEACHING_PRODUCTION.json")
    cor = load(EVIDENCE / "AUTHENTIC_CORPUS.json")
    write(ROOT / "teaching_data_manifest.json", {
        "source_corpus": cor, "instruction_teaching": seq, "student_release": receipt["release_id"],
        "authentic_dialogues": 0,
        "scope": "Project-authored scoring, teacher synthesis and source-native observations are separate."
    })
    lex = load(ROOT / "lexical_class_manifest.json")
    pred = load(ROOT / "predicate_manifest.json")
    batches = []

    def batch(identity, kind, inputs, outputs, sources, counts, release, notes):
        batches.append({"batch_id": identity, "batch_kind": kind, "input_hashes": list(inputs),
                        "output_hashes": list(outputs), "source_ids": sources, "counts": counts,
                        "student_release_id": release, "created_at": "2026-12-01", "notes": notes})

    for item in lex["batch_fingerprints"]:
        pins = [item["source_inputs"]["cow_normalized"]["sha256"]]
        sources = ["COW-1.1"]
        if item["batch_id"] != "BATCH-LEX-0001":
            sources.append("OMW-EN-2.0")
        batch(item["batch_id"], "LEXICAL", pins, [item["database_sha256"], item["manifest_sha256"]],
              sources, item["statistics"], item["em01_release"],
              ["Native class methods, class type projection and revert evidence live in LEXICAL_VERIFICATION."])
    for index, (identity, count) in enumerate(sorted(pred["batch_counts"].items()), 1):
        name = f"predicates-{index:02}.psv"
        batch(identity, "PREDICATE", [digest(ROOT / "sco" / "predicates.py")],
              [pred["teacher_files"][name], digest(EVIDENCE / "PREDICATE_VALIDATION.json")],
              ["OA:SC01:TEACHER-VALENCY", "COW-1.1"],
              {"accepted": count, "compiled": count, "typed_chart_controls": count * 2},
              receipt["release_id"], ["COW corroborates observed form/POS. Valency is teacher-curated."])
    for filename, kind in (("grammar_manifest.json", "GRAMMAR"), ("def_manifest.json", "DEF")):
        item = load(ROOT / filename)
        batch(item["batch_id"], kind,
              [value for value in item["input_hashes"].values() if len(value) == 64],
              item["output_hashes"].values(), ["OA:SC01:TEACHER", "OA-SF01"],
              item["counts"], receipt["release_id"], ["The separately audited component is in " + filename])
    batch("BATCH-REL-0001", "RELATION",
          [lex["batch_fingerprints"][-1]["source_inputs"]["cow_normalized"]["sha256"]],
          [digest(ROOT / "relation_manifest.json")], ["COW-1.1", "OMW-EN-2.0"],
          {"native_cow": 14704, "forward_ili_candidates": 44156}, receipt["release_id"],
          ["Distinct namespaces, intended uses and direction preserved."])
    batch("BATCH-EXAMPLE-0001", "EXAMPLE", [cor["tatoeba_source_sha256"]], [cor["corpus_sha256"]],
          ["OA-SF01-TREEBANK", "TATOEBA-CMN-LOCAL"],
          {"local_authentic_unique": cor["unique_authentic_sentences"], "scored_or_probed_by_student": 98},
          None, ["Evidence and evaluation assets. Two-arm execution is recorded in REAL_INPUT_RESULTS."])
    batch("BATCH-EXAMPLE-0002", "EXAMPLE", [seq["contract_source_sha256"]], seq["output_files_sha256"].values(),
          [seq["evidence_id"]], {"synthetic_annotations": seq["teacher_curated_authored_annotation_records"],
              "contrast_pairs": seq["contrastive_pairs"]}, None,
          ["Synthetic instructions from authored contracts. Different evidence from source annotation."])
    batch("BATCH-DIALOGUE-0001", "DIALOGUE", [seq["contract_source_sha256"]],
          [seq["output_files_sha256"]["dialogues.jsonl"]], [seq["evidence_id"]],
          {"synthetic_dialogues": seq["synthetic_dialogues"], "authentic_dialogues": 0,
              "evaluated_dialogues": seq["dialogue_probe"]}, None,
          ["Student probes and gold scores are in REAL_INPUT_RESULTS; no world-state injection."])
    validate = Draft202012Validator(load(ROOT / "schemas" / "teaching_batch.schema.json"))
    for row in batches:
        validate.validate(row)
    write(ROOT / "production_manifest.json", {
        "task": "SEMANTIC-CONTENT-01", "batch_schema": "Draft 2020-12 validated", "batches": batches,
        "final_student_release": receipt["release_id"], "teacher_api_calls": 0,
        "full_chinese_grammar_status": "PARTIAL", "relations_status": "NATIVE_COUNT_BELOW_TARGET",
        "real_text_status": "PARTIAL"})
    audit_runtime()
    print("Validated production batches:", len(batches), "student release:", receipt["release_id"])


def audit_runtime():
    modules = {}
    for name in ("runtime.py", "lexical.py", "predicates.py", "grammar.py", "semantic_defs.py"):
        path = ROOT / "sco" / name
        imports = set()
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                imports.add(node.module.split(".")[0])
            if isinstance(node, ast.Import):
                imports.update(alias.name.split(".")[0] for alias in node.names)
        if imports & {"openai", "ollama", "urllib", "socket", "requests", "torch", "httpx", "transformers", "subprocess"}:
            raise ValueError("forbidden model/network dependency in student")
        modules[name] = {"sha256": digest(path), "imports": sorted(imports)}
    write(EVIDENCE / "RUNTIME_STATIC_AUDIT.json", {"files": modules,
          "forbidden_model_network_process_imports": 0, "dynamic_probe": "evidence/REAL_INPUT_RESULTS.json"})


if __name__ == "__main__":
    if len(sys.argv) > 1:
        sys.path.insert(0, sys.argv[1])
    build()
