"""Produce and exercise isolated SC01 Predicate Classes against real GE03.

Codex, 2026-12-01. Teacher contracts are source-independent. The optional
COW support join identifies a form and POS only; CPB/CFN stay their own schemes.
"""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import file_digest, sha256
import json
from pathlib import Path
import sys

MODULE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(MODULE), str(MODULE.with_name("semantic-foundation-01"))]

from sco.predicates import CONTENT, ROLE_NAMESPACE, SOURCE, TYPES, PredicateDefsMixin, PredicateIndex, read_contracts
from sfo.inject import chart_module
from sfo.runtime_lexicon import LexicalClasses, nominal
from sfo.runtime_rules import entries
from sfo.runtime_semantics import SemanticDefs

PINS = {
    "COW-1.1": "17558fa34235d18892078158dac05c915cf9623510a5e2169f022dc176afbe79",
    "CFN-1.0-DOC-SAMPLES": "e5e97fb1b596aa10d0cbd6b5f8b59d96a451bb05d1543bd0d0254c53dbe68171",
    "CPB-1.0-PREVIEW": "225c3c388af9eaceb6ed2a619ba6d1cedb1fa4726868e8a74dc2c6c51d684a8c",
}
WITNESS = {
    "person": ("小明", "小李", "小王"),
    "organization": ("研究所", "博物馆", "图书委员会"),
    "thing": ("物件甲", "物件乙", "物件丙"),
    "location": ("会场", "桥边", "码头"),
    "abstract": ("指标", "结论", "规定"),
    "event": ("演出", "会议", "开幕式"),
}


class Defs(PredicateDefsMixin, SemanticDefs):
    pass


def digest(path):
    with path.open("rb") as data:
        return file_digest(data, "sha256").hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(canonical(data) + b"\n")


def verify_source(directory):
    prior = json.loads((directory / "conversion_manifest.json").read_bytes())
    declared = {item["source_id"]: item for item in prior["sources"]}
    files = {}
    for source, fingerprint in PINS.items():
        output = declared[source]["output"]
        path = directory / output["path"]
        actual = digest(path)
        if actual != output["sha256"] or actual != fingerprint or path.stat().st_size != output["bytes"]:
            raise ValueError(f"drift in frozen predicate input {source}")
        files[source] = path
    return files


def support(directory, contracts):
    files = verify_source(directory)
    forms = {record.surface for record in contracts}
    matched = defaultdict(list)
    with files["COW-1.1"].open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            k = row["knowledge"]
            if row["record_kind"] != "lexical_sense" or k.get("lemma") not in forms or k.get("pos") != "v":
                continue
            matched[k["lemma"]].append({"lexical_sense_id": k["sense_id"], "synset_id": k["synset_id"],
                                        "evidence_id": row["evidence"][0]["evidence_id"],
                                        "attestation_scope": "FORM_AND_POS_ONLY",
                                        "provenance": row["provenance"]})
    references = []
    for name in ("CFN-1.0-DOC-SAMPLES", "CPB-1.0-PREVIEW"):
        with files[name].open(encoding="utf-8") as stream:
            for line in stream:
                row = json.loads(line)
                item = {"source_id": name, "kind": row["record_kind"], "data_disposition": "LOCAL_ONLY",
                        "evidence": row["evidence"], "provenance": row["provenance"], "status": "CANDIDATE"}
                # Keep role fields and evidence verbatim. A syntax map is not a
                # general license for our generic subject and object roles.
                if row["record_kind"] == "predicate_roleset":
                    item["native_role_namespace"] = "CPB-1.0-PREVIEW:" + row["knowledge"]["roleset_id"]
                    item["native_role_spec"] = row["knowledge"]
                elif row["record_kind"] == "frame_schema":
                    item["native_role_namespace"] = "CFN-1.0-FE"
                    item["native_role_spec"] = row["knowledge"]
                else:
                    item["native_role_namespace"] = "CFN-1.0-FE"
                    item["native_role_spec"] = row["arguments"]
                references.append(item)
    return matched, references, {source: {"path": path.name, "bytes": path.stat().st_size, "sha256": PINS[source]}
                                 for source, path in files.items()}


def make_witness(record, negative=False):
    # These controlled type witnesses use named fixtures, not natural-language
    # corpus gold or per-verb teacher examples.
    arguments = []
    for i, slot in enumerate(record.slots):
        allowed = slot.accepted[0]
        if negative and i == 0:
            allowed = next(iter(sorted(TYPES - set(slot.accepted))))
        arguments.append((WITNESS[allowed][i], allowed))
    surface = record.surface
    if record.category == "VD":
        order = [0, "verb", 2, 1]
    else:
        order = [0, "verb", *list(range(1, len(arguments)))]
    return arguments, order, "".join(surface if term == "verb" else arguments[term][0] for term in order)


def chart_controls(chart, record):
    index = PredicateIndex((record,))
    specs = {item["grammar_id"]: item for item in entries()}
    bind, event = record.signature()["grammar_mapping"]
    defs = Defs(chart.Reject)
    used = []
    for name in (bind, event):
        rule = specs[name]
        owner = getattr(defs, rule["operation"])
        def compose(values, owner=owner, rule=rule):
            result = owner(tuple(value.data for value in values), **rule["params"])
            return chart.Value(rule["lhs"], result)
        used.append(chart.Rule(name, rule["lhs"], tuple(chart.Slot(x) for x in rule["slots"]),
                               compose, source=tuple(rule["evidence_ids"]), effects=("READ_ONLY",), bindings=False))
    executable = chart.compile_rules(used)
    tests = {}
    for name, negative in (("positive", False), ("wrong_subject_type", True)):
        arguments, order, text = make_witness(record, negative=negative)
        edges = list(index.lattice(chart, text))
        start = 0
        for term in order:
            if term == "verb":
                start += len(record.surface)
                continue
            label, kind = arguments[term]
            value = nominal(label, kind, kind, start)
            edges.append(chart.Edge(start, start + len(label), "NP", chart.Value("NP", value),
                                    features=(("entity_type", kind),)))
            start += len(label)
        result = chart.parse(text, edges, executable, roots=("S",))
        selected = result["semantic_ir"]["data"] if result["status"] == "OK" else None
        trace = result["trace"]
        ancestry = set(trace[-1]["best_ancestry"]) if selected else set()
        grammar_ids = sorted({node["construction_id"] for node in trace
                              if node["event"] == "construction_applied" and node["node"] in ancestry})
        if negative:
            if selected is not None or "predicate_type:" not in str(result["rejections"]):
                raise ValueError(f"failed typed rejection: {record.identity}")
        else:
            expected = {slot.name: arg[0] for slot, arg in zip(record.slots, arguments)}
            if (selected is None or selected["predicate_class_id"] != record.identity or
                    {role: nominal["id"] for role, nominal in selected["roles"].items()} != expected or
                    set(grammar_ids) != {bind, event}):
                raise ValueError(f"failed positive role binding: {record.identity}")
        tests[name] = {"origin": "SYNTHETIC_TYPED_FIXTURE", "text": text, "inputs": arguments,
                       "status": result["status"], "selected": selected,
                       "trace_sha256": sha256(canonical(trace)).hexdigest(),
                       "grammar_ids_used": grammar_ids,
                       "rejections": result["rejections"]}
    return tests


def generate(args):
    contracts = read_contracts(args.content)
    rows = {record.identity: record for record in contracts if args.batch is None or record.batch == args.batch}
    if not rows:
        raise ValueError("no contracts matched the requested predicate batch")
    observations, source_native, inputs = support(args.normalized, tuple(rows.values()))
    chart = chart_module(args.chart)
    learned = []
    test_digests = {}
    batch_counts = Counter()
    for key, record in rows.items():
        tests = chart_controls(chart, record)
        row = record.record("VALIDATED", [dict(value, purpose=name) for name, value in tests.items()])
        learned.append(row)
        test_digests[key] = {name: result["trace_sha256"] for name, result in tests.items()}
        batch_counts[record.batch] += 1
    output = args.private
    local_path = output / "predicate_class_records.json"
    support_path = output / "lexical_attestation.json"
    refs_path = output / "predicate_native_observations.json"
    write(local_path, learned)
    write(support_path, observations)
    write(refs_path, source_native)
    findings = {"version": "oa-sc01-predicates/1.0", "unique_classes": len(learned), "compiled": len(learned),
                "regression_passing_classes": len(learned), "distinct_python_types": len({type(x) for x in PredicateIndex(rows.values()).by_id.values()}),
                "distinct_forms": len({item.surface for item in rows.values()}),
                "teacher_role_namespace": ROLE_NAMESPACE, "source_native_candidate_records": len(source_native),
                "activation_boundary": "AVAILABLE_TO_RELEASE; ACTIVE only when a verified native release selects IDs",
                "transformation": "teacher authored sense and typed slots; source joins corroborate form/POS only",
                "cow_lexically_attested_forms": len(observations),
                "teacher_forms_without_cow_attestation": len({r.surface for r in rows.values()}) - len(observations),
                "cow_lexical_observations": sum(map(len, observations.values())), "source_inputs": inputs,
                "batch_counts": dict(batch_counts), "typed_chart_positive_and_negative": 2 * len(learned),
                "external_teacher_api_calls": 0, "model_calls_in_controls": 0,
                "private_outputs": {path.name: digest(path) for path in (local_path, support_path, refs_path)},
                "teacher_files": {path.name: digest(path) for path in sorted(args.content.glob("predicates-*.psv"))},
                "predicate_ids": sorted(rows), "control_trace_sha256": test_digests}
    write(args.manifest, findings)
    print(json.dumps({key: value for key, value in findings.items()
                      if key not in {"source_inputs", "control_trace_sha256", "predicate_ids"}}, ensure_ascii=False))


def main():
    parser = ArgumentParser(description=__doc__)
    for key in ("normalized", "chart", "private", "manifest"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--content", type=Path, default=CONTENT)
    parser.add_argument("--batch")
    generate(parser.parse_args())


if __name__ == "__main__":
    main()
