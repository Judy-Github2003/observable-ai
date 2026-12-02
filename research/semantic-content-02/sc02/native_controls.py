"""Live semantic controls for SC02. Codex, 2026-12-02."""
from argparse import ArgumentParser
import json
from collections import Counter
from pathlib import Path

from .runtime import Student, inherited_paths, publish_prior, research_release
from .store import digest, write


def id_range(kind):
    return f"OA:SC02:{kind}:", f"OA:SC02:{kind};"


def pick(store, kind, condition="", parameters=()):
    sql = "SELECT body FROM knowledge WHERE id>=? AND id<?"
    if condition:
        sql += " AND " + condition
    value = store.connection.execute(sql + " LIMIT 1", (*id_range(kind), *parameters)).fetchone()
    return json.loads(value[0]) if value else None


def native_grammar(root, runtime, store):
    from sources_grammar import checked_source, grammar_applications, grammar_patterns, read_sentences, structural_graph

    contracts = {}
    for (body,) in store.connection.execute("SELECT body FROM knowledge WHERE id>=? AND id<?", id_range("GRAMMAR_ABSTRACTION")):
        record = json.loads(body)
        data = record["semantic_payload"]
        c = data["constraints"]
        a, b = c["marked"], c["other"]
        signature = (data["topology"], data["semantic_contribution"], c["head_upos"], a["relation"],
                     a["upos"], a["position"], b["relation"], b["upos"], b["position"],
                     a["feature"], a["feature_value"])
        contracts[signature] = record
    if not contracts:
        return None

    results, seen = [], set()
    for split in ("dev", "test"):
        heldout, _ = checked_source(root, split)
        for sentence in read_sentences(heldout, Counter()):
            if sentence.chapter in seen:
                continue
            for shape, head, _child, _other in grammar_patterns(sentence, grammar_applications(sentence)):
                record = contracts.get(shape)
                if record is None:
                    continue
                witnesses = record["semantic_payload"]["source_witnesses"]
                if any(row["chapter"] == sentence.chapter or row["text_sha256"] == sentence.text_hash
                       for row in witnesses):
                    continue
                structure = structural_graph(sentence, head["id"])
                current = runtime.grammar_on_graph(record["record_id"], structure)
                negative = runtime.grammar_on_graph(record["record_id"], dict(structure, direction="DEPENDENT_TO_GOVERNOR"))
                assert current["result"]["matched"] and not negative["result"]["matched"]
                results.append(digest(current["native_trace"]))
                seen.add(sentence.chapter)
                break
            if len(results) == 20:
                break
        if len(results) == 20:
            break
    assert results, "no held-out source graph used an active contract"
    return {"matched_heldout_native_structures": len(results), "reversed_controls_rejected": len(results),
            "different_heldout_chapters": len(seen), "trace_sha256": digest(results)}


def verify(root, db):
    prior = publish_prior(*inherited_paths(root))
    release = research_release(prior, db)
    runtime = Student(release)
    store = release.store
    results = {}
    try:
        relation = pick(store, "DIRECTED_LEXICAL_RELATION")
        if relation:
            payload = relation["semantic_payload"]
            a, b, ns = payload["from_id"], payload["to_id"], payload["namespace"]
            forward = runtime.relation_direction(relation["record_id"], a, b, ns)
            backwards = runtime.relation_direction(relation["record_id"], b, a, ns)
            assert forward["result"]["status"] == "MATCH" and backwards["result"]["status"] == "QUARANTINED"
            results["directed_relation"] = {"forward": "MATCH", "reverse": "QUARANTINED",
                                            "trace_sha256": digest(forward["native_trace"])}
        context = pick(store, "WSD_CONTEXT_OBSERVATION")
        if context:
            data = context["semantic_payload"]
            positive = runtime.contextual_sense(data["form"], data["context"])
            control = runtime.contextual_sense(data["form"], "不属于这个源样本的同形表达。")
            assert positive["result"]["status"] in {"RESOLVED", "AMBIGUOUS"} and control["result"]["status"] == "UNKNOWN"
            results["context_sense"] = {"positive": positive["result"]["status"], "altered_context": "UNKNOWN",
                                        "trace_sha256": digest(positive["native_trace"])}
        sense = pick(store, "LEXICAL_SENSE_CLASS", "query=?", ("银行",))
        if sense is None:
            sense = pick(store, "LEXICAL_SENSE_CLASS", "LENGTH(query) > 1")
        if sense:
            from .runtime import as_sense
            candidate = as_sense(sense)
            form = candidate.FORM
            out = runtime.analyze(f"用知网查“{form}”的义项")
            control = runtime.analyze("用知网查“遥遥不存在毫无来源”的义项")
            assert out["status"] in {"RESOLVED", "AMBIGUOUS"} and control["status"] == "UNKNOWN"
            results["natural_language_source_query"] = {"existing": out["status"], "negative": "UNKNOWN",
                        "model_calls": out["model_calls"] + control["model_calls"],
                        "trace_sha256": digest(out["trace"])}
        for kind in ("ARGUMENT_BINDING", "EVENT_ARGUMENT", "DISCOURSE_RELATION", "DIALOGUE_STATE_UPDATE"):
            child = pick(store, kind, "json_array_length(body,'$.dependencies') > 0")
            if not child:
                continue
            parent = child["dependencies"][0]
            active = runtime.compose_evidence(parent, child["record_id"])
            rev = runtime.compose_evidence(child["record_id"], parent)
            assert active["result"]["status"] == "COMPOSED" and rev["result"]["status"] == "UNKNOWN"
            results[kind] = {"forward": "COMPOSED", "reverse": "UNKNOWN",
                             "trace_sha256": digest(active["native_trace"])}
        frame = pick(store, "VALENCY_FRAME")
        if frame:
            payload = frame["semantic_payload"]
            offered = {"scheme": payload["scheme"], "namespace": payload["slot_namespace"],
                       "signature": payload["signature"]}
            correct = runtime.verify_predicate(frame["record_id"], payload["predicate"], offered)
            invalid = runtime.verify_predicate(frame["record_id"], payload["predicate"], dict(offered, namespace="different"))
            assert correct["result"]["status"] == "MATCH" and invalid["result"]["status"] == "UNKNOWN"
            results["predicate_frame"] = {"licensed": "MATCH", "foreign_namespace": "UNKNOWN",
                                          "trace_sha256": digest(correct["native_trace"])}
        grammar = native_grammar(root, runtime, store)
        if grammar:
            results["grammar_native_holdout"] = grammar
        return {"release_id": release.identity, "controls": results, "runtime_model_dependencies": []}
    finally:
        store.connection.close()


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, required=True)
    cli.add_argument("--db", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    receipt = verify(args.root, args.db)
    write(args.out, receipt)
    print(json.dumps(receipt, ensure_ascii=False))
