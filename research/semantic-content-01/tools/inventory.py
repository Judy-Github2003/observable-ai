"""Audit the actual frozen content and reusable assets. Codex, 2026-12-01."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import file_digest
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parents[1]

TATOEBA = "datasets/staging/DATA-01/bilingual/tatoeba/cmn_sentences.tsv.bz2"
TATOEBA_SHA = "262a48cacb7693f6e47a2c4c42f216a5c45dd28b9b62014b159628cc908e8fcc"


def load(path):
    return json.loads(path.read_bytes())


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def write(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write("\n")


def asset(root, relative, expected=None, *, disposition):
    path = root / relative
    if not path.is_file():
        return {"path_from_project_root": relative, "state": "MISSING", "disposition": disposition}
    current = digest(path)
    if expected and current != expected:
        raise ValueError(f"previously pinned source changed: {relative}")
    return {"path_from_project_root": relative, "bytes": path.stat().st_size, "sha256": current,
            "state": "PIN_MATCH" if expected else "PRESENT_HASH_RECORDED", "disposition": disposition}


def audit(root):
    previous = HERE.with_name("semantic-foundation-01")
    sys.path.insert(0, str(previous))
    from sfo import runtime_lexicon, runtime_rules
    lines = runtime_rules.entries()
    frames = tuple(runtime_lexicon.frames())
    # Separate lexical entries, project senses and observed corpus items.
    people, things, places = (set(runtime_lexicon.DEFAULT_PEOPLE), set(runtime_lexicon.THINGS),
                              set(runtime_lexicon.PLACES))
    words = people | things | places | set(runtime_lexicon.ADJECTIVES) | set(runtime_lexicon.CLASSIFIERS)
    sf = root / "build/semantic-foundation-01"
    prj = load(sf / "private/source_lexicon.json")
    release = load(sf / "private/isolated-exam-lf/release.json")
    if len(lines) != len(release["rules"]):
        raise ValueError("frozen grammar receipt mismatch")
    prior_state = root / "build/nlp-knowledge-01/private/teaching/state"
    native_id = (prior_state / "CURRENT").read_text(encoding="ascii").strip()
    old_release_rel = f"build/nlp-knowledge-01/private/teaching/state/releases/{native_id}.json"
    old = load(root / old_release_rel)["payload"]
    prior_kinds = Counter(row["kind"] for row in old["items"].values())

    normalized = "build/nlp-foundation-01/normalized"
    previous_conv = load(root / normalized / "conversion_manifest.json")
    resources = {item["source_id"]: item for item in previous_conv["sources"] if "output" in item}
    reuse = {source: asset(root, f"{normalized}/{row['output']['path']}", row["output"]["sha256"],
                           disposition=disposition)
             for source, disposition in {
                 "COW-1.1": "LOCAL_PRIMARY_LEXICAL_AND_RELATION", "HOWNET-OPEN": "HOLD_UNRESOLVED_DATA_TERMS",
                 "OMW-EN-2.0": "LOCAL_SCOPED_ONLY", "CPB-1.0-PREVIEW": "PREVIEW_ONLY_EXACT_TERMS_REQUIRED",
                 "CFN-1.0-DOC-SAMPLES": "DOC_SAMPLE_ONLY", "UD-ZH-GSDSIMP": "HISTORICAL_TRAIN_AND_SPLIT_AUDIT",
             }.items() for row in [resources[source]]}
    current_tree = load(previous / "treebank_manifest.json")
    tree_path = "build/semantic-foundation-01/private/treebank/sentences.jsonl"
    pin = next(row["sha256"] for row in current_tree["private_files"] if row["path"] == "sentences.jsonl")
    reuse["SF01-TREEBANK"] = asset(root, tree_path, pin, disposition="LOCAL_CORPUS_REUSE_BY_PROFILE")
    reuse["NLPK-RESEARCH-STATE"] = asset(root, old_release_rel, disposition="FROZEN_DO_NOT_OVERWRITE")
    reuse["TATOEBA-CMN-LOCAL"] = asset(root, TATOEBA, TATOEBA_SHA, disposition="LOCAL_AUTHENTIC_SENTENCES")
    reuse["COW-RAW"] = asset(root, "build/nlp-foundation-01/raw/lexical/cow-1.1.tar.xz",
                             "93e9357dda50a38ce626904c2229479afa177df74d9c504aebfeba06ff2f241e",
                             disposition="PINNED_SOURCE")
    for name, folder in (("LOCAL-CEDICT","datasets/staging/ZH-DATA-03R/raw/cedict/cedict_1_0_ts_utf-8_mdbg.txt.gz"),
                         ("NATIVE-GE03","build/grammar-engine-03/worktree/experiments/grammar-engine-03/student/chart.py"),
                         ("NATIVE-EM01","build/executable-memory-01/worktree/experiments/executable-memory-01/prototype/memory.py")):
        reuse[name] = asset(root, folder, disposition="REUSE_WHEN_REQUIRED")
    return {"root": "C:/自研逻辑模型", "assets": reuse, "frozen": {
        "sf01_nominal_candidate_surface_forms": len(people | things | places),
        "sf01_people": len(people), "sf01_things": len(things), "sf01_places": len(places),
        "sf01_form_kinds_union_including_adjective_classifier": len(words),
        "sf01_predicate_frame_instances": len(frames),
        "sf01_distinct_predicate_strings": len({f.predicate for f in frames}),
        "sf01_predicate_aliases": len({f.spelling for f in frames}),
        "sf01_grammar_rules": len(lines), "sf01_reviewed_def_operation_names": len({c["operation"] for c in lines}),
        "sf01_imported_active_forms": len(prj), "sf01_imported_active_senses": sum(map(len, prj.values())),
        "sf01_local_research_release": release["release_id"], "sf01_registered_native_grants": len(release["rules"]),
        "sf01_treebank_records": current_tree["total_treebank_sentences"],
        "nlpk_release": native_id, "nlpk_items_by_kind": dict(prior_kinds), "nlpk_active_items": len(old["items"]),
        "nlpk_observations": len(old["observations"]),
        "same_spelling_join_policy": "no global sense identity merge",
        "remaining_lexical_gap": "prior source lookup did not supply typed chart role edges"
    }}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    result = audit(args.root)
    write(args.out, result)
    print(json.dumps(result["frozen"], ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()

