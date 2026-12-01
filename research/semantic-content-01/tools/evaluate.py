"""Freeze, isolate, and score the SC01 before/after examination. Codex, 2026-12-01."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from shutil import copy2, copytree
from statistics import median
import sys
from tempfile import TemporaryDirectory

from inventory import digest, write

ROOT = Path(__file__).resolve().parents[1]
SF01 = ROOT.with_name("semantic-foundation-01")


def load(path):
    return json.loads(path.read_bytes())


def stable(obj):
    return sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def treebank_inputs(tree_path, project):
    pin = load(ROOT / "evidence" / "INVENTORY.json")["assets"]["SF01-TREEBANK"]["sha256"]
    if digest(tree_path) != pin:
        raise ValueError("treebank freeze changed")
    train = set()
    test = {}
    for line in tree_path.open(encoding="utf-8"):
        row = json.loads(line)
        source = row["source_refs"][0]["source_id"]
        if source != "UD-GSDSIMP":
            continue
        identity = row["raw_text_sha256"]
        if row["split"] == "TRAIN":
            train.add(identity)
        if row["split"] == "TEST":
            test[identity] = row
    strict_ids = sorted(test.keys() - train)[:32]
    if len(strict_ids) != 32:
        raise ValueError("could not reconstruct the historical 32 real-text probe")
    docs = []
    for index, identity in enumerate(strict_ids, 1):
        row = test[identity]
        spans = {(token["span"]["start"], token["span"]["end"])
                 for token in row["views"]["tokens"] if token.get("span") and token["node_kind"] == "word"}
        docs.append({"id": f"GSDSIMP-{index:02}", "bucket": "frozen_gsdsimp",
                     "turns": [row["raw_text"]], "native_spans": sorted(spans)})
    inherited = load(SF01 / "tests" / "heldout.json")
    if digest(SF01 / "tests" / "heldout.json") != "7989edb73d0062cae85ed8621aad6760f65324a6f49a9c47c5f36e21ebe5179b":
        raise ValueError("historical project gold changed")
    docs.extend({"id": row["document_id"], "bucket": "sf01_regression",
                 "turns": [turn["text"] for turn in row["turns"]], "gold": row["turns"]}
                for row in inherited["documents"])
    return docs


def prepare(args, scratch, records, sf_eval):
    protocol, packages = sf_eval.prepare_supervisor(scratch, args)
    stage = scratch / "stage"
    for subfolder in ("app", "inputs", "state", "native"):
        (stage / subfolder).mkdir(parents=True, exist_ok=True)
    # Stage only explicit student code and its activated data bundle, no exam gold.
    app = stage / "app"
    ignore = lambda _folder, paths: [p for p in paths if p == "__pycache__" or p.endswith(".pyc")]
    (app / "sco").mkdir()
    for name in ("runtime.py", "grammar.py", "semantic_defs.py", "lexical.py", "predicates.py"):
        copy2(ROOT / "sco" / name, app / "sco" / name)
    if (ROOT / "content").is_dir():
        copytree(ROOT / "content", app / "content", ignore=ignore)
    (app / "sfo").mkdir()
    for name in ("runtime.py", "inject.py", "runtime_lexicon.py", "runtime_rules.py", "runtime_semantics.py"):
        copy2(SF01 / "sfo" / name, app / "sfo" / name)
    copy2(ROOT / "tools" / "isolated_student.py", app / "isolated_student.py")
    copy2(args.protocol_tools / "isolated_student.py", app / "nlpk_isolation.py")
    copy2(args.chart / "chart.py", stage / "native" / "chart.py")
    copy2(args.em01 / "memory.py", stage / "native" / "memory.py")
    copy2(args.baseline_lexicon, stage / "state" / "baseline_projection.json")
    lexical = stage / "state" / "lexical"
    lexical.mkdir()
    for filename in ("lexicon.sqlite", "manifest.json"):
        copy2(args.lexical / filename, lexical / filename)
    write(stage / "inputs" / "questions.json", [{"id": row["id"], "turns": row["turns"]} for row in records])
    maps = sf_eval.forward_only_probes(args.prior)
    write(stage / "inputs" / "intervention.json", {"directed_ili": list(maps.values())})
    write(stage / "inputs" / "probe_paths.json", ["/mnt/c", "/proc/version", "/source/COW-1.1.jsonl",
          "/source/OMW-EN-2.0.jsonl", "/source/TATOEBA-CMN.tsv.bz2", "/source/GSDSimp.conllu"])
    return protocol, packages, stage


def nodes(value):
    if not isinstance(value, dict):
        return
    if "kind" in value:
        yield value
    for name in ("left", "right", "content", "body", "reference_event", "event"):
        yield from nodes(value.get(name))


def semantic_kind(value):
    return value.get("kind") if isinstance(value, dict) else None


def roles(value, subject, text):
    broad_subject = {"subject", "actor", "agent", "experiencer", "source", "cause", "holder", "mover", "giver",
                     "recipient", "writer", "reader", "keeper", "buyer", "inspector", "repairer", "observer", "returner",
                     "possessor", "wearer", "speaker", "communicator", "creator", "cultivator", "entity", "numerator",
                     "patient", "theme", "vehicle", "sitter"}
    broad_object = {"object", "theme", "patient", "stimulus", "satisfied_need", "message", "target", "artifact",
                    "content", "standard", "destination", "product", "plant", "property", "attribute", "wearable",
                    "goods", "referent", "recipient", "phenomenon", "possessed"}
    output = set()
    for name, entry in value.get("roles", {}).items():
        if name not in (broad_subject if subject else broad_object):
            continue
        if isinstance(entry, str):
            output.add(entry)
        details = value.get("role_details", {}).get(name)
        if isinstance(details, dict):
            if isinstance(details.get("head"), str):
                output.add(details["head"])
            span = details.get("span")
            if span and all(isinstance(n, int) for n in span) and len(span) == 2:
                output.add(text[slice(*span)])
    return output


def score_sentence(record, response):
    gold, text = record["gold"], record["turns"][0]
    all_nodes = list(nodes(response.get("semantic_ir")))
    target_predicate = gold["predicate"]
    matches = [node for node in all_nodes if isinstance(node.get("predicate"), str)
               and node["predicate"] in tuple(gold.get("predicate_alternatives", [target_predicate]))]
    if target_predicate == "比":
        matches.extend(node for node in all_nodes if node.get("relation") == "COMPARE")
    if target_predicate == "有":
        matches.extend(node for node in all_nodes if node.get("relation") in {"EXISTS", "POSSESSION"})
    if target_predicate == "是":
        matches.extend(node for node in all_nodes if node.get("relation") in {"IDENTITY", "CLASSIFICATION"})
    fields = {"predicate": bool(matches)}
    for name in ("subject", "object"):
        wanted = gold.get(name)
        if not wanted:
            continue
        fields[name] = any(wanted in supplied or
                           any(supplied_word.endswith(wanted) and len(wanted) >= 2 for supplied_word in supplied)
                           for supplied in [roles(node, name == "subject", text) for node in matches])
    if gold.get("speech"):
        fields["speech"] = response["trace"].get("speech_act") == gold["speech"]
    if gold.get("operator"):
        fields["operator"] = any(node.get("operator") == gold["operator"] for node in all_nodes)
    if gold.get("relation"):
        fields["relation"] = any(node.get("relation") == gold["relation"] for node in all_nodes)
    return fields


def failure(response, scored=None):
    if response["status"] == "AMBIGUOUS":
        return "AMBIGUOUS"
    trace = response["trace"]
    reason = trace.get("reason", "")
    chart = trace.get("chart") or {}
    if response["status"] == "RESOLVED":
        if scored and (not scored.get("operator", True) or not scored.get("speech", True)):
            return "SCOPE_MISSING"
        return "SEMANTIC_COMPOSITION_MISSING"
    if "unfilled:" in reason or "predicate_class" in reason:
        return "VALENCY_MISSING"
    if reason.startswith(("reference:", "plural_", "no_previous_")):
        return "DIALOGUE_STATE_MISSING"
    if reason == "search_budget_exhausted":
        return "IMPLEMENTATION_BUG"
    if chart.get("metrics", {}).get("uncovered_offsets"):
        return "LEXICAL_MISSING"
    if reason == "no_complete_typed_derivation":
        if not any(edge.get("predicate_id") for edge in trace.get("lexical", ())):
            return "PREDICATE_CLASS_MISSING"
        return "GRAMMAR_MISSING"
    return "UNKNOWN_FOR_VALID_REASON"


def summarize(records, answers, sf_eval):
    result = {}
    for arm, dataset in answers.items():
        counters, detail = {}, []
        def group(key):
            return counters.setdefault(key, {"rows": 0, "latency_ns": [], "status": Counter(), "exact": 0,
                                            "false_accepts": 0, "failures": Counter(), "field_hits": Counter(),
                                            "field_gold": Counter(), "complete_dialogues": 0,
                                            "native_spans": 0, "lattice_exact_spans": 0})
        for record in records:
            summary = group(record["bucket"])
            exacts = []
            for n, item in enumerate(dataset[record["id"]], 1):
                response = item["response"]
                status = response["status"]
                trace = response["trace"]
                scored = None
                correct = None
                if record["bucket"] in {"authentic_annotated", "targeted_authentic"}:
                    scored = score_sentence(record, response)
                    correct = status == "RESOLVED" and all(scored.values())
                elif record["bucket"] == "sf01_regression":
                    target = record["gold"][n - 1]
                    correct = sf_eval.new_metrics(target, response, n)["exact"]
                elif record["bucket"] == "synthetic_dialogue":
                    gold = record["gold"][n - 1]
                    got = response.get("semantic_ir")
                    if gold["kind"] == "REPAIR":
                        # Actual revision must produce the replacement event.
                        gold = gold["replacement"]
                    if gold["kind"] == "DISCOURSE_POINT":
                        gold = gold["body"]
                    correct = status == "RESOLVED" and sf_eval.subset(gold, got or {})
                spans = {tuple(edge["span"]) for edge in trace.get("lexical", ()) if "span" in edge}
                gold_spans = {tuple(span) for span in record.get("native_spans", ())}
                summary["rows"] += 1
                summary["status"][status] += 1
                summary["latency_ns"].append(item["ns"])
                summary["native_spans"] += len(gold_spans)
                summary["lattice_exact_spans"] += len(gold_spans & spans)
                if correct is not None:
                    summary["exact"] += correct
                    summary["false_accepts"] += status == "RESOLVED" and not correct
                    exacts.append(correct)
                if scored:
                    for label, ok in scored.items():
                        summary["field_gold"][label] += 1
                        summary["field_hits"][label] += ok
                label = failure(response, scored) if correct is False or (correct is None and status != "RESOLVED") else None
                if label:
                    summary["failures"][label] += 1
                detail.append({"id":record["id"],"turn":n,"bucket":record["bucket"],"status":status,
                               "exact":correct,"scored_fields":scored,"earliest_failure_model":label,
                               "new_classes":trace.get("selected_class_ids", []),
                               "new_predicates":trace.get("selected_predicate_class_ids", []),
                               "defs":trace.get("selected_def_ids", []),
                               "grammar":trace.get("grammar_ids_used", []),
                               "evidence_count":len(trace.get("evidence_ids", [])),
                               "trace_sha256":trace.get("trace_sha256", stable(trace))})
            if len(exacts) > 1 and all(exacts):
                summary["complete_dialogues"] += 1
        for group_row in counters.values():
            group_row["median_ms"] = round(median(group_row.pop("latency_ns")) / 10**6, 5)
        result[arm] = {"by_bucket": counters, "details": detail,
                       "answer_sha256": stable({doc:[row["response"] for row in turns] for doc, turns in dataset.items()})}
    return result


def main():
    parser = ArgumentParser(description=__doc__)
    for name in ("chart","em01","lexical","baseline-lexicon","debs","sqlite_deb","prior",
                 "treebank","exam","teaching","out","report"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--distro", default="ARLS-R03-Course-debian")
    parser.add_argument("--protocol-tools", type=Path, default=SF01.with_name("nlp-knowledge-01") / "tools")
    args = parser.parse_args()
    sys.path.insert(0, str(SF01 / "tools"))
    from importlib.util import module_from_spec, spec_from_file_location
    spec = spec_from_file_location("sf_evaluation_contract", SF01 / "tools" / "evaluate.py")
    sf_eval = module_from_spec(spec)
    spec.loader.exec_module(sf_eval)
    sf_eval.ROOT = SF01
    expected = load(ROOT / "evidence" / "AUTHENTIC_CORPUS.json")["authentic_exam_sha256"]
    if digest(args.exam) != expected:
        raise ValueError("authentic exam bytes changed after pre-injection freeze")
    dialogue_input = load(ROOT / "evidence" / "TEACHING_PRODUCTION.json")["output_files_sha256"]
    if digest(args.teaching) != dialogue_input["authored_dialogue_probe.json"]:
        raise ValueError("authored dialogue test moved")
    records = treebank_inputs(args.treebank, ROOT)
    records.extend({"id":f"TA-{i:02}","bucket":row.get("stratum","authentic_annotated"),"turns":[row["text"]],"gold":row["gold"]}
                   for i,row in enumerate(load(args.exam),1))
    records.extend({"id":f"DLG-{i:02}","bucket":"synthetic_dialogue","turns":[turn["text"] for turn in row["turns"]],
                    "gold":[turn["semantic_ir"] for turn in row["turns"]]} for i,row in enumerate(load(args.teaching),1))
    with TemporaryDirectory(prefix="sc01-stage-") as temp:
        protocol, packages, stage = prepare(args, Path(temp), records, sf_eval)
        sys.path.insert(0, str(protocol))
        from linux_bridge import run
        run(packages, stage, "evaluate", args.out.resolve(), args.distro, args.out.with_suffix(".log"))
    result = summarize(records, load(args.out / "answers.json"), sf_eval)
    found = load(args.out / "release.json")
    output = {"release": found, "answers":result, "authentic_gold_sha256":expected,
              "isolation":load(args.out / "isolation.json"),
              "native_interventions":load(args.out / "interventions.json"),
              "scoring_scope": "42 mixed-complexity and 24 focused authentic Tatoeba texts with project-authored semantic conditions, "
                               "32 original UD span probes, historic project gold and a separate authored dialogue probe"}
    write(args.report, output)
    print(json.dumps({arm:summary["by_bucket"] for arm,summary in result.items()},ensure_ascii=False))


if __name__ == "__main__":
    main()

