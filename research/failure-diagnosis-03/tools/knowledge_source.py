"""Codex, 2026-12-02. Verify actual native-source witnesses and compiled activation."""
from collections import Counter
from contextlib import closing
from pathlib import Path
import json
import sqlite3
import sys
import zipfile

from fda3.knowledge import code_ref, file_sha, fingerprint


def immutable(path):
    con = sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    con.execute("PRAGMA query_only=1")
    return closing(con)


def normalized(path, target):
    token = json.dumps(target).encode()
    with path.open("rb") as stream:
        for ordinal, data in enumerate(stream, 1):
            if token not in data:
                continue
            row = json.loads(data)
            if row["provenance"]["source_records"][0]["record_id"] == target:
                return row, ordinal
    raise ValueError("No exact normalized native ID")


def lifecycle(build, options, pins, task):
    research = task.parent
    for parent in ("nlp-foundation-01", "semantic-content-02", "semantic-conversion-01"):
        sys.path.append(str(research / parent))
    from adapters.lexical import wn_lmf, _data_member, parse_kdml
    from compile_sources import COW_POS, build_cow, compile_overlay, syntax_contracts, build_ud
    from sources_grammar import checked_source, read_sentences
    from sources_lexical import hownet_senses
    from unicodedata import normalize

    original = build / "nlp-foundation-01"
    root = build.parent
    package = research / "nlp-foundation-01"
    docs = {row["source_id"]: row for row in json.loads((package / "resource_manifest.json").read_bytes())}
    normal_manifest = json.loads((original / "normalized/conversion_manifest.json").read_bytes())
    normal_pins = {row["source_id"]: row["output"] for row in normal_manifest["sources"] if "output" in row}
    run = build / "failure-diagnosis-03/private"
    fresh = run / "knowledge_overlay_recompiled.sqlite"
    native = run / "knowledge_native_recompile_v2/reviewed_mappings.json"
    if file_sha(fresh) != pins["overlay"] or file_sha(native) != file_sha(options["source_overlay"]):
        raise ValueError("Knowledge release replay differs from frozen E3")
    compile_result = json.loads((run / "knowledge_overlay_recompiled.json").read_bytes())
    b1_path = run / "knowledge_as_srl_lifecycle/KNOWLEDGE_CAUSAL.json"
    b1 = json.loads(b1_path.read_bytes())
    assert b1["exact_native_alignment"] and b1["outcomes"]["baseline"]["witness_used"]
    assert b1["outcomes"]["baseline"] == b1["outcomes"]["restore"] == b1["outcomes"]["sham"]
    assert b1["outcomes"]["treatment_unmapped"]["retained"] == 0
    markers = []

    def asset(source):
        spec = docs[source]
        file = spec["files"][0]
        raw = original / "raw" / file["path"]
        ir = original / "normalized" / normal_pins[source]["path"]
        if file_sha(raw) != file["sha256"] or file_sha(ir) != normal_pins[source]["sha256"]:
            raise ValueError("Lexical source or normalization SHA drift")
        return spec, file, raw, ir

    with immutable(fresh) as db:
        cow = db.execute("SELECT form,identity,category,evidence FROM lexical WHERE form=? ORDER BY identity",
                         ("五香卤肉",)).fetchone()
        ud = db.execute("SELECT kind,key,source,pattern,examples,support FROM contract "
                        "WHERE kind='construction' AND key='active' AND source='UD-CHINESE-GSD' ORDER BY pattern").fetchone()
    c_kind, c_file, c_raw, c_ir = asset("COW-1.1")
    c_native = cow[1].removeprefix("OA:SCV2:SENSE:COW-1.1:")
    c_norm, c_line = normalized(c_ir, c_native)
    c_found = next(x for x in wn_lmf(c_raw, c_kind, c_file)
                   if x["provenance"]["source_records"][0]["record_id"] == c_native
                   and x["record_kind"] == "lexical_sense")
    assert c_found["knowledge"] == c_norm["knowledge"]
    know = c_found["knowledge"]
    assert (normalize("NFC", know["lemma"]).strip(), cow[1], COW_POS[know["pos"]],
            "OA:SCV2:EVIDENCE:COW-1.1:" + c_native) == cow
    markers.append({"source": "COW-1.1", "row_key": fingerprint([pins["overlay"], "lexical", cow[:2]]),
                    "asset_sha256": file_sha(c_raw), "record": c_native, "normalized_line": c_line,
                    "raw_record_sha256": fingerprint(c_found["source_native"]), "normalized_sha256": fingerprint(c_norm),
                    "compiled_sha256": fingerprint(cow), "compile_code": code_ref(build_cow),
                    "normalize_code": code_ref(wn_lmf), "activate_code": code_ref(compile_overlay),
                    "activation_scope": "byte-identical isolated SCVC overlay rebuild"})

    with immutable(options["source"]) as db:
        h_id, body = db.execute("SELECT id,body FROM knowledge WHERE query=? AND source='HOWNET-OPEN' "
                                "AND kind='LEXICAL_SENSE_CLASS' ORDER BY id", ("羹",)).fetchone()
        record = json.loads(body)
        batch = db.execute("SELECT digest,total FROM batch WHERE id=?", (record["batch_id"],)).fetchone()
    h_kind, _, h_raw, h_ir = asset("HOWNET-OPEN")
    h_native = record["semantic_payload"]["native_sense_id"]
    h_norm, h_line = normalized(h_ir, h_native)
    member = "HowNet_dict_complete"
    member_pins = {row["path"]: row["sha256"] for row in h_kind["metadata"]["archive_members"]}
    with zipfile.ZipFile(h_raw) as archive:
        raw = _data_member(archive, member, member_pins[member])[h_native]
    assert raw["No"] == h_native and raw["ch_word"] == h_norm["knowledge"]["forms"]["zh"]
    assert parse_kdml(raw["Def"]) == h_norm["knowledge"]["definition_tree"]
    survivor = next(row for row in hownet_senses(root) if row["key"] == h_native)
    assert survivor["payload"] == record["semantic_payload"] and batch
    markers.append({"source": "HOWNET-OPEN", "row_key": fingerprint([pins["source"], "knowledge", (h_id,)]),
                    "asset_sha256": file_sha(h_raw), "record": h_native, "normalized_line": h_line,
                    "raw_record_sha256": fingerprint(raw), "normalized_sha256": fingerprint(h_norm),
                    "compiled_sha256": fingerprint(survivor), "compile_code": code_ref(hownet_senses),
                    "normalize_code": code_ref(parse_kdml), "activate_code": code_ref(immutable),
                    "batch_sha256": fingerprint(batch), "activation_scope": "historical active membership verified readonly; transaction not replayed"})

    ud_pin = json.loads((build / "semantic-resource-02/private/UD-CHINESE-GSD.receipt.json").read_bytes())
    ud_path, ud_sha = checked_source(root, "train", source="UD-CHINESE-GSD", commit=ud_pin["commit"],
                                     licence=ud_pin["data_license"])
    witness = json.loads(ud[4])[0]
    ordinal = int(witness.rsplit(":", 1)[1])
    sentence = next(value for i, value in enumerate(read_sentences(ud_path, Counter(),
                                                                  fallback_chapter="gsd-train"), 1)
                    if i == ordinal)
    shapes = [(kind, {"namespace": "UD/GSD", **pattern}) for kind, pattern in syntax_contracts(sentence)]
    assert (ud[1], json.loads(ud[3])) in shapes and ud_sha in witness
    markers.append({"source": "UD-CHINESE-GSD", "row_key": fingerprint([pins["overlay"], "contract", ud[:4]]),
                    "asset_sha256": ud_sha, "record": ordinal, "normalized_line": ordinal,
                    "raw_record_sha256": sentence.text_hash, "normalized_sha256": fingerprint(shapes),
                    "compiled_sha256": fingerprint(ud), "compile_code": code_ref(build_ud),
                    "normalize_code": code_ref(read_sentences), "activate_code": code_ref(compile_overlay),
                    "activation_scope": "byte-identical isolated SCVC overlay rebuild; local UD syntax support"})
    public = {
        "source_witnesses": [row["source"] for row in markers] + ["AS-SRL"],
        "SCVC_overlay_sha256": file_sha(fresh), "SCVC_overlay_exact": True,
        "AS_SRL_native_mapping_sha256": file_sha(native), "AS_SRL_exact": True,
        "SCVC_build_counts": {key: compile_result[key] for key in
                              ("compiled_cow_lexemes", "compiled_patterns", "contract_kinds",
                               "lazy_lexical_observations", "holdout_labels_read")},
        "AS_SRL_replay_receipt_sha256": file_sha(b1_path),
        "AS_SRL_private_graph_sha256": b1["private_evidence_sha256"],
        "AS_SRL_output": {"baseline": b1["outcomes"]["baseline"]["retained"],
                          "remove": b1["outcomes"]["treatment_unmapped"]["retained"],
                          "restore": b1["outcomes"]["restore"]["retained"],
                          "wrong_mapping": b1["outcomes"]["wrong_mapping"]["retained"],
                          "witness_only_removed": b1["outcomes"]["withhold_witness"]["retained"]},
        "historical_transaction": "HISTORICAL_PROVENANCE_GAP",
    }
    return markers, public


def record_activation(trace, markers, release):
    scope = "knowledge/source-activation"
    trace.scope(scope, {"kind": "exact pinned source-record pipeline", "selected": len(markers)},
                completed=True, captured=True, comparable=True)
    output = {}
    for entry in markers:
        def obj(kind, payload):
            return trace.obj(kind, payload, scope_id=scope, retain=True)
        asset = obj("SOURCE_ASSET", {"source": entry["source"], "sha256": entry["asset_sha256"]})
        record = obj("SOURCE_ROW", {"identity_sha256": fingerprint(entry["record"]),
                                     "record_sha256": entry["raw_record_sha256"]})
        trace.event("pinned_raw_source_read", [asset], [record], code=entry["normalize_code"],
                    scope_id=scope, relation="LOOKED_UP")
        norm = obj("NORMALIZED_SOURCE_ROW", {"sha256": entry["normalized_sha256"],
                                               "location": entry["normalized_line"]})
        trace.event("replay_native_normalization", [record], [norm], code=entry["normalize_code"],
                    scope_id=scope, relation="DERIVED_FROM")
        compiled = obj("KNOWLEDGE_RECORD", {"sha256": entry["compiled_sha256"]})
        trace.event("compile_verified_record", [norm], [compiled], code=entry["compile_code"],
                    scope_id=scope, relation="DERIVED_FROM")
        activation = obj("ACTIVE_KNOWLEDGE_RECORD", {"release": release, "primary_key_sha256": entry["row_key"]})
        trace.event("verify_active_release_membership", [compiled], [activation], code=entry["activate_code"],
                    scope_id=scope, relation="ACTIVATED_IN_RELEASE",
                    details={"scope": entry["activation_scope"]})
        output[entry["row_key"]] = activation
    return output
