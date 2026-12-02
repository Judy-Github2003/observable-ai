"""Codex, 2026-12-02. Replay frozen E3 caches, actual rows and knowledge ablations."""
from argparse import ArgumentParser
from collections import Counter
from functools import wraps
from pathlib import Path
from time import perf_counter
import gzip
import json
import sys

TASK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK))
from fda3.knowledge import SourceObserver, file_sha, fingerprint


PROBES = (
    ("k1", "小明喝羹", "HowNet"),
    ("k2", "小明吃五香卤肉", "COW"),
    ("k3", "小明吃苹果", "lexical-competition"),
    ("k4", "教室有桌子", "AS-SRL"),
    ("k5", "小明把苹果给小红", "UD"),
    ("k6", "地图在哪里", "question-control"),
)


def projection(value):
    return {
        "functional": {name: value.get(name) for name in ("status", "graph", "decision")},
        "candidate_sequence": [{key: row.get(key) for key in ("candidate_id", "graph", "score", "evidence")}
                               for row in value["interpretations"]],
    }


def committed_behavior(value):
    return value["status"], value["graph"], (value["decision"] or {}).get("accepted")


def environment(build):
    sl = build / "semantic-learning-02"
    base = sl / "private/release-E3"
    sys.path.insert(0, str(TASK.parent / "failure-diagnosis-02"))
    sys.path.insert(0, str(base / "app"))
    from sl02.runtime import verify_environment
    paths = {
        "source": build / "semantic-content-02/private/release.sqlite",
        "overlay": build / "semantic-conversion-02/private/evaluation/final-offline-paired/stage/state/source_contracts.sqlite",
        "context_overlay": build / "semantic-conversion-02/private/micls-context-r02.json",
    }
    manifest = json.loads((base / "RELEASE_MANIFEST.json").read_bytes())
    for name, pin in manifest["runtime_and_replay_tools_sha256"].items():
        if file_sha(base / "app" / name) != pin:
            raise ValueError("Frozen E3 code pin mismatch")
    frozen, pins, _ = verify_environment(sl / "ref-fda", **paths)
    weight = base / "data/release_weights.json"
    overlay = base / "data/source_overlay.json"
    for path, key in ((weight, "weights_sha256"), (overlay, "private_source_overlay_sha256")):
        if file_sha(path) != manifest[key]:
            raise ValueError("Frozen E3 source or checkpoint drift")
    weights = {key: data for key, data in json.loads(weight.read_bytes()).items()
               if key in {"event_weights", "role_weights", "root_weights"}}
    return frozen, {**paths, **weights, "source_overlay": overlay}, pins, manifest


def run_one(engine, observer, text, label):
    observer.start(text, label)
    value = projection(engine.parse(text, "b", 2048, beam=16, diagnostic=True))
    return value, observer.finish()


def clear_research_lookups(engine):
    for fn in (engine.source_lexemes, engine.source_support, engine.sources._lexemes_cached,
               engine.sources.contracts, engine.sources.support):
        fn.cache_clear()


def run_cache(frozen, options, pins, release, private, selected_sources):
    from fda2.core import Trace
    from sl02.runtime import open_engine
    from knowledge_source import record_activation
    summary = {}
    for identity, text, family in PROBES:
        with open_engine(frozen, arm="ABCD", **options) as engine:
            off = projection(engine.parse(text, "b", 2048, beam=16, diagnostic=True))
            clear_research_lookups(engine)
            observer = SourceObserver(Trace(f"FDA03:{identity}:cache", {"release": release, "asset_pins": pins}),
                                      pins, release)
            observer.activations = record_activation(observer.trace, selected_sources, release)
            with observer.attach(engine):
                cold, a = run_one(engine, observer, text, "cold")
                hot, b = run_one(engine, observer, text, "hot")
                observer.start(text, "invalidate")
                clear_research_lookups(engine)
                invalidate = observer.finish()
                refilled, refill = run_one(engine, observer, text, "refilled")
                observer.release = fingerprint([release, "synthetic metadata epoch mismatch"])
                stale, stale_stats = run_one(engine, observer, text, "stale_metadata_probe")
                observer.release = release
            if observer.pending_errors:
                raise RuntimeError(f"Observer runtime errors: {Counter(observer.pending_errors)}")
            late_observer = SourceObserver(Trace(f"FDA03:{identity}:late", {"release": release}), pins, release)
            with late_observer.attach(engine):
                late, late_stats = run_one(engine, late_observer, text, "started_after_existing_fill")
            if late_observer.pending_errors:
                raise RuntimeError("Late-start observation encountered errors")
            summary[identity] = {"family": family, "off_cold_hot_refilled_stale_late_equal": off == cold == hot == refilled == stale == late,
                                 "cold": a, "hot": b, "invalidate": invalidate, "refilled": refill,
                                 "metadata_stale": stale_stats, "late_start": late_stats,
                                 "recipients": observer.row_recipient_edges}
            private.append({"id": identity, "inputs": text, "outputs": {"off": off, "cold": cold, "hot": hot,
                            "refilled": refilled, "metadata_stale": stale, "late_start": late},
                            "complete_trace": observer.trace.snapshot(), "validated": observer.trace.validate(),
                            "late_trace": late_observer.trace.snapshot(),
                            "late_trace_validated": late_observer.trace.validate()})
    return summary


def run_necessity(frozen, options, pins, release, private):
    from fda2.core import Trace
    from sl02.runtime import open_engine
    outcomes = {}
    for identity, text, family in PROBES[:3]:
        def execute(label, blocked):
            observer = SourceObserver(Trace(f"FDA03:{identity}:ablate:{label}", {"release": release}), pins, release)
            with open_engine(frozen, arm="ABCD", **options) as engine:
                # Alter one row in a fresh experiment instance only, after its SQL return.
                original = engine.sources._fetch_lexemes
                if blocked:
                    @wraps(original.__func__)
                    def filtered(*args, **kwargs):
                        result = original(*args, **kwargs)
                        return {form: [row for row in rows if row.key != blocked] for form, rows in result.items()}
                    engine.sources._fetch_lexemes = filtered
                with observer.attach(engine):
                    outcome, receipt = run_one(engine, observer, text, label)
                if observer.pending_errors:
                    raise RuntimeError("Observer ablation errors")
                observer.trace.validate()
                return outcome, receipt, observer

        off, baseline_stats, baseline = execute("baseline", None)
        if not baseline.observed_senses:
            outcomes[identity] = {"family": family, "result": "NO_OBSERVED_SOURCE_CONSUMPTION"}
            continue
        selected = max(baseline.observed_senses, key=lambda key: (baseline.observed_senses[key], key))
        unused = next((ref for ref in baseline.refs if ref != selected and ref not in baseline.observed_senses
                       and (ref.startswith("OA:SC02:LEXICAL_SENSE_CLASS:") or ref.startswith("OA:SCV2:SENSE:"))), None)
        treatments = {}
        for label, key in (("treatment", selected), ("sham", "FDA03:unrelated:unavailable"),
                           ("restore", None), ("negative", unused or "FDA03:unrelated:unavailable")):
            result, stats, observer = execute(label, key)
            treatments[label] = {"result": result, "stats": stats, "trace": observer.trace.snapshot()}
        stable = off == treatments["sham"]["result"] == treatments["restore"]["result"]
        negative = off == treatments["negative"]["result"]
        treated = treatments["treatment"]["result"]
        changed = off["functional"] != treated["functional"]
        changed_committed = committed_behavior(off["functional"]) != committed_behavior(treated["functional"])
        changed_candidates = off["candidate_sequence"] != treated["candidate_sequence"]
        classification = "OBSERVED_CONSUMPTION_NO_FINAL_CHANGE" if stable and negative and not changed else "HYPOTHESIS"
        outcomes[identity] = {"family": family, "source_key_hash": fingerprint(selected),
                              "positive_consumptions": baseline.observed_senses[selected],
                              "sham_and_restore_exact": stable, "negative_exact": negative,
                              "same_size_returned_negative_available": unused is not None,
                              "functional_output_changed": changed, "committed_behavior_changed": changed_committed,
                              "candidate_sequence_changed": changed_candidates,
                              "observation": classification, "baseline_query_stats": baseline_stats}
        private.append({"id": identity, "selected_record": selected, "baseline": off, "interventions": treatments,
                        "baseline_trace": baseline.trace.snapshot()})
    return outcomes


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--build", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    frozen, options, pins, manifest = environment(args.build)
    from sl02.runtime import deny_network
    from knowledge_source import lifecycle
    external = deny_network()
    args.output.mkdir(parents=True, exist_ok=False)
    release = manifest["candidate_commit"]
    start = perf_counter()
    private = []
    selected, compile_receipt = lifecycle(args.build, options, pins, TASK)
    cache = run_cache(frozen, options, pins, release, private, selected)
    necessity = run_necessity(frozen, options, pins, release, private)
    artifact = args.output / "KNOWLEDGE.private.json.gz"
    with gzip.open(artifact, "wt", encoding="utf8") as target:
        json.dump({"sources": selected, "runtime": private}, target, ensure_ascii=False, separators=(",", ":"))
    results = {"task": "FDA-03", "frozen_runtime": release, "status": "PARTIAL",
               "lifecycle": compile_receipt, "cache": cache, "necessity": necessity,
               "all_functional_observation_pairs_equal": all(
                   item["off_cold_hot_refilled_stale_late_equal"] for item in cache.values()),
               "private_artifact_sha256": file_sha(artifact), "sockets": dict(external),
               "elapsed_seconds": perf_counter() - start}
    summary = args.output / "KNOWLEDGE_LIFECYCLE.json"
    summary.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(results, ensure_ascii=False))


if __name__ == "__main__":
    main()
