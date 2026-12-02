"""Codex, 2026-12-02. Actual AS-SRL source-to-use and single-mapping interventions."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import gzip
import json
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fda2.causal import Trial, assess as assess_controlled
from fda2.core import Trace, digest
from fda2.knowledge import code_ref, deactivate, file_sha, partition_witnesses, read_normalized


TARGET = "OA:SL02:SOURCE-FRAME:sl02-src:exist-place:locative:1"
PREDICATE, FORM, REQUEST = "sl02-src:exist-place", "有", "教室有桌子"


def main():
    parser = ArgumentParser(description=__doc__)
    for name in ("build", "compiled", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    p = parser.parse_args()
    sl = p.build / "semantic-learning-02"
    frozen_release = sl / "private/release-E3"
    sys.path.insert(0, str(frozen_release / "app"))
    from sl02.runtime import checksum, deny_network, open_engine, verify_environment
    from sl02.native import aligned
    from sl02.source_frames import install_source_frames, source_anchors, source_layouts
    from sl02.events import LocalEvents
    from tools.audit_native import PINS, LICENSE, records
    from tools.b_compile import decide, native_identity
    from tools.run_research import read_records, replay_case
    paths = {
        "source": p.build / "semantic-content-02/private/release.sqlite",
        "overlay": p.build / "semantic-conversion-02/private/evaluation/final-offline-paired/stage/state/source_contracts.sqlite",
        "context_overlay": p.build / "semantic-conversion-02/private/micls-context-r02.json",
    }
    frozen, assets, _ = verify_environment(sl / "ref-fda", **paths)
    from fda.core import RunContext, digest as fda_digest
    from fda.interventions import Replay, assess
    data = p.build / "semantic-resource-02/private/downloads/AS-SRL"
    raw_path = data / "aishell_srl_train_data_audio.json"
    assert file_sha(raw_path) == PINS["train"] and file_sha(data / "LICENSE") == LICENSE
    runtime_manifest = json.loads((frozen_release / "RELEASE_MANIFEST.json").read_bytes())
    weight_file = frozen_release / "data/release_weights.json"
    mapping = p.compiled / "reviewed_mappings.json"
    assert checksum(mapping) == runtime_manifest["private_source_overlay_sha256"]
    assert checksum(weight_file) == runtime_manifest["weights_sha256"]
    weights = {k: v for k, v in json.loads(weight_file.read_bytes()).items()
               if k in {"event_weights", "role_weights", "root_weights"}}
    compiled = json.loads(mapping.read_bytes())
    compiled_private = p.compiled / "train.private.jsonl"
    witness = compiled["contracts"][TARGET]["witnesses"][0]
    proof = next(row for row in read_records(compiled_private)
                 if row["exact_normalized_source_evidence"]
                 and witness in row["exact_normalized_source_evidence"][2]
                 and TARGET in {item["contract"] for item in row["options"]})
    source_row = next(item for item in records(raw_path) if item["id"] == proof["official_row_id"])
    native_id, normalized_id, witnesses = proof["exact_normalized_source_evidence"]
    normalized, query = read_normalized(paths["source"], normalized_id)
    assert normalized and witness in normalized["evidence_ids"] and witness in witnesses
    assert any(row.get("native_record_id") == native_id for row in normalized["source_lineage"])
    native = next(row for row in source_row["srl"] if row["pred"] == proof["form"] and
                  aligned(source_row["sentence"], row.get("position"), row["pred"]) == tuple(proof["anchor"]))
    native_roles = [(x["role"], x["value"], aligned(source_row["sentence"], x["position"], x["value"]))
                    for x in native["arguments"]]
    sql = normalized["semantic_payload"]
    # The compiler's text hash is a raw UTF-8 digest, not a JSON content hash.
    source_key = native_identity(sha256(source_row["sentence"].encode()).hexdigest(), proof["form"],
                                 proof["anchor"], [(label, span) for label, _, span in native_roles])
    sql_key = native_identity(sql["text_sha256"], sql["predicate"],
                              (sql["predicate_span"]["start"], sql["predicate_span"]["end"]),
                              [(item["native_role"], (item["span"]["start"], item["span"]["end"]))
                               for item in sql["roles"]])
    assert source_key == sql_key
    p.output.mkdir(parents=True, exist_ok=False)
    no_witness = p.output / "unattested.private.json"
    no_witness.write_text(json.dumps(partition_witnesses(compiled, TARGET)), encoding="utf8")
    attempts = deny_network()
    context_data = {"release": runtime_manifest["candidate_commit"], "runtime_sha256": runtime_manifest["runtime_hash"],
                    "assets_sha256": assets,
                    "compiled_sha256": checksum(mapping), "weights_sha256": checksum(weight_file),
                    "route": "b", "budget": 2048, "beam": 16, "input_sha256": digest(REQUEST)}
    trace = Trace("fda02-b1-source-to-runtime", context_data)
    trace.scope("compile", "One replayed AS-SRL train source occurrence, exact code-point alignment, normalized row and witness",
                completed=True, captured=True, comparable=True)
    native_file = trace.obj("source_asset", {"sha256": PINS["train"], "license_sha256": LICENSE, "split": "train"},
                            scope_id="compile", origin="archive", ref={"asset": "AS-SRL/train"})
    raw = trace.obj("native_occurrence", native, scope_id="compile", origin="source",
                    occurrence=proof["id"], ref={"native_row": source_row["id"]})
    trace.event("read_source_json", [native_file], [raw], code=code_ref(records), scope_id="compile")
    normalized_node = trace.obj("normalized_release_record", normalized, scope_id="compile", origin="source",
                                occurrence=normalized_id, ref={"primary_key": normalized_id})
    sql_asset = trace.obj("source_asset", {"sha256": assets["source"], "mode": "immutable"}, scope_id="compile",
                          origin="archive", ref={"asset": "SC02/release.sqlite"})
    trace.event("read_release_primary_key", [sql_asset], [normalized_node], code=code_ref(read_normalized),
                scope_id="compile", details=query)
    exact = trace.obj("compiled_contract_witness", {"contract": TARGET, "witness": witness, "key": source_key},
                      scope_id="compile", origin="compiler")
    from tools.b_compile import run as compile_tool
    trace.event("compile_contract_from_matched_occurrence", [raw, normalized_node], [exact],
                code=code_ref(compile_tool), scope_id="compile",
                details={"projection_code": code_ref(decide), "private_compile_manifest": checksum(compiled_private)})
    overlay_node = trace.obj("compiled_release", {"sha256": checksum(mapping)}, scope_id="compile", origin="compiler")
    trace.event("activate_compiled_file", [exact], [overlay_node], code=code_ref(compile_tool), scope_id="compile")
    context = RunContext(fda_digest([REQUEST]), context_data["release"], assets,
                         {"route": "b", "budget": 2048, "beam": 16, "weights": checksum(weight_file)})
    outcomes, full_rows = {}, {}
    started = perf_counter()
    for arm in ("baseline", "treatment_unmapped", "sham", "restore", "inactive_sham", "inactive_restore",
                "wrong_mapping", "withhold_witness", "scope_negative"):
        surface = "老师有桌子" if arm == "scope_negative" else REQUEST
        with open_engine(frozen, arm="ABCD", source_overlay=no_witness if arm == "withhold_witness" else mapping,
                         **paths, **weights) as engine:
            if arm in ("treatment_unmapped", "inactive_sham", "inactive_restore"):
                deactivate(engine, PREDICATE, FORM)
            if arm == "wrong_mapping":
                deactivate(engine, PREDICATE, FORM, engine.sl02_source_contracts[("possess", FORM)])
            elif arm in ("sham", "inactive_sham"):
                deactivate(engine, "sl02-src:conduct-activity", "进行")
            anchors = [(a, b, frame.key) for a, b, frame in source_anchors(engine, surface, 0, len(surface))
                       if frame.key == PREDICATE]
            args = SimpleNamespace(cap=100000, run="fda02-b1", historical_trace=True,
                                   route="b", budget=2048, training_capture=True)
            result, _, captured = replay_case(engine, arm, [surface], context, args, "full")
            turn, = result["turns"]
            rows = [x for x in captured["ranked"][0] if x["graph"].get("predicate") == PREDICATE]
            source_rows = [x for x in captured["local"] if x["event"] == "sl02_event"
                           and x["data"]["frame"] == PREDICATE]
            stage = {"anchor_hits": len(anchors), "loaded_mapping": (PREDICATE, FORM) in engine.sl02_source_contracts,
                     "source_calls": len(source_rows), "retained": len(rows),
                     "witness_used": any(witness in x["evidence"] for x in rows),
                     "all_selected_witnesses": sum(x in frozenset(w for k in rows for w in k["evidence"])
                                                   for x in compiled["contracts"][TARGET]["witnesses"])}
            outcomes[arm] = stage
            full_rows[arm] = {"anchors": anchors, "runtime": engine.sl02_source_receipt,
                              "source_calls": source_rows, "retained": rows, "dropped": captured["parents"]}
            full_rows[arm]["decision"] = turn
            if arm == "baseline":
                assert stage["witness_used"] and source_rows and not captured["parents"]
                activated = trace.obj("active_mapping", {"contract": TARGET, "predicate": PREDICATE, "form": FORM},
                                      origin="asset_load")
                trace.event("install_source_contract", [overlay_node], [activated], code=code_ref(install_source_frames))
                request = trace.obj("raw_input", surface, origin="public_probe")
                selected = trace.obj("source_anchor", anchors, origin="execution")
                trace.event("source_anchor_lookup", [request, activated], [selected], code=code_ref(source_anchors))
                # The actual emitted candidate has the same frame and source layout as the retained candidate.
                local_row, retained_row = next((a, b) for b in rows for a in source_rows
                                               if a["data"]["graph"] == b["graph"])
                local = trace.obj("local_event", local_row, origin="execution")
                trace.event("source_layout_and_compose", [request, selected, activated], [local],
                            code=code_ref(LocalEvents._emit_layout), details={"layout_lookup": code_ref(source_layouts)})
                output = trace.obj("retained_graph", retained_row, origin="execution")
                trace.event("retain_source_graph", [local], [output], code=code_ref(type(engine)._retain_roots))
                if retained_row["graph"] == turn["top1"]:
                    from solver02.scoring import choose
                    decision = trace.obj("decision", turn["decision"], origin="execution")
                    trace.event("judge_retained_source_graph", [output], [decision], code=code_ref(choose))
    def replay(arm, factor=()):
        stage = outcomes[arm]
        passed = bool(stage["source_calls"] and stage["retained"])
        return Replay("witness-public-probe", context.invariant_hash, factor, passed, float(not passed),
                      digest(stage), "FDA02:B1:" + arm)
    causality = assess(replay("baseline"), replay("treatment_unmapped", ("mapping_removed",)),
                       replay("restore"), sham=replay("sham", ("unrelated_mapping_removed",)))
    restored_mapping = assess(replay("treatment_unmapped"), replay("baseline", ("mapping_activated",)),
                              replay("inactive_restore"), sham=replay("inactive_sham", ("unrelated_mapping_removed",)))
    def trial(label, arm):
        stage = outcomes[arm]
        state = full_rows[arm]["decision"]["state"] or {}
        safe = not any(state.get(key) for key in ("verified_world_write", "external_action"))
        return Trial.observed(label, context_data, stage, "FDA02:B1:" + arm,
                              target=bool(stage["source_calls"] and stage["retained"]), safe=safe)
    causal = assess_controlled(
        trial("baseline", "treatment_unmapped"), trial("treatment", "baseline"),
        trial("sham", "inactive_sham"), trial("restore", "inactive_restore"), trial("negative", "wrong_mapping"),
        cause="KNOWLEDGE_NOT_ACTIVATED", local=True,
        definition="At least one emitted and retained exact position-frame candidate in the authored probe.",
    )
    assert outcomes["restore"] == outcomes["baseline"] == outcomes["sham"]
    assert outcomes["withhold_witness"]["retained"] and not outcomes["withhold_witness"]["witness_used"]
    assert not any(outcomes[a]["retained"] for a in ("treatment_unmapped", "wrong_mapping", "scope_negative"))
    absent, absent_query = read_normalized(paths["source"], "FDA02-NOT-AN-EXISTING-RECORD")
    assert absent is None
    priv = p.output / "knowledge.private.json.gz"
    with gzip.open(priv, "wt", encoding="utf8") as out:
        json.dump({"trace": trace.snapshot(), "raw": source_row, "normalized": normalized, "compile": proof,
                   "runtime": full_rows}, out, ensure_ascii=False)
    summary = {"task": "FDA-02", "cohort": "one attested AS-SRL train witness; one authored probe with controls",
               "recompiled_overlay_sha256": checksum(mapping), "recompiled_overlay_matches_original": True,
               "original_train_sha256": PINS["train"], "license_file_sha256": LICENSE, "exact_native_alignment": True,
               "sql_plan": query["plan"], "sql_exact_lookup_hits": query["hits"], "sql_miss_control": absent_query["hits"],
               "private_evidence_sha256": checksum(priv), "outcomes": outcomes, "fda_v1_removal": causality,
               "fda_v1_activation": restored_mapping, "fda_v2_activation": causal,
               "validation": trace.validate(), "sockets": dict(attempts), "seconds": perf_counter() - started,
               "limits": ["This replays SL02 native compilation; older SC02 release conversion is joined by exact content/span identity.",
                          "Provenance receipt support is removed separately from functional mapping.",
                          "Scope negative uses different input and is not a causal contrast."]}
    (p.output / "KNOWLEDGE_CAUSAL.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
                                                  encoding="utf8")
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
