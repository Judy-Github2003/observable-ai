"""Compare the pinned SC01/SC02 archive and V2 on the original input questions.

Codex, 2026-12-02. The 66-case score uses the original scorer with a disclosed
projection of V2 inputs to the legacy fields. Other schemas remain separate.
"""
from argparse import ArgumentParser
from collections import Counter
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import sys

from freeze import file_sha, dump, read_lines


MODULE = Path(__file__).resolve().parents[1]
OP = {"negation": "NEGATION", "necessary": "NECESSITY", "must": "OBLIGATION",
      "conditional": "CONDITION", "possible": "POSSIBILITY", "reported": "REPORTED",
      "cause": "CAUSE", "question": "QUESTION"}
REL = {"possess": "POSSESSION", "exist": "EXISTS", "identity": "IDENTITY",
       "classify": "CLASSIFICATION", "compare": "COMPARE"}


def module_at(name, path):
    spec = spec_from_file_location(name, path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def legacy_tree(graph, surfaces, text):
    if not isinstance(graph, dict):
        return None
    if graph.get("kind") == "event":
        key = graph["predicate"]
        possible = sorted((surface for surface in surfaces.get(key, ()) if surface in text),
                          key=lambda v: (-len(v), v))
        roles = {role: value.get("name") for role, value in graph.get("roles", {}).items()
                 if isinstance(value, dict) and value.get("name")}
        # Preserve the surface predicate only if the V2 frame actually licensed it.
        result = {"kind": "EVENT", "predicate": possible[0] if possible else key, "roles": roles}
        if key in REL:
            result["relation"] = REL[key]
        if key in {"classify", "identity"}:
            result["kind"] = "RELATION"
            if "entity" in roles:
                roles["theme"] = roles["entity"]
            if "class" in roles:
                roles["object"] = roles["class"]
        return result
    if graph.get("operator"):
        actual = graph["operator"]
        trees = [legacy_tree(child, surfaces, text) for child in graph.get("args", [])]
        filled = [tree for tree in trees if tree]
        result = {"kind": "LOGIC", "operator": OP.get(actual, actual.upper())}
        if actual == "conditional":
            result["relation"] = "CONDITION"
        for role, fill in zip(("body", "right", "content"), filled):
            result[role] = fill
        return result
    return None


def archive_paths(project):
    audit = project / "build/semantic-content-02/private/final-offline"
    gold = project / "build/semantic-content-01/private/corpus-r2/authentic_exam.json"
    return audit / "stage/inputs/questions.json", audit / "output/answers.json", gold


def prepare(project, out):
    questions, _, gold = archive_paths(project)
    expected = json.loads((MODULE.with_name("semantic-content-01") /
                           "evidence/AUTHENTIC_CORPUS.json").read_bytes())["authentic_exam_sha256"]
    if file_sha(gold) != expected:
        raise ValueError("historical semantic references changed")
    if out.exists():
        raise FileExistsError(out)
    records = json.loads(questions.read_bytes())
    dump(out, (row | {"group": "dialogue_sessions" if len(row["turns"]) > 1 else "historical"}
               for row in records))
    return {"documents": len(records), "turns": sum(len(row["turns"]) for row in records),
            "new_format_input_sha256": file_sha(out), "original_input_sha256": file_sha(questions),
            "frozen_66_gold_sha256": expected}


def score(project, new_answers, out):
    questions, archived, gold = archive_paths(project)
    records = {row["id"]: row["turns"] for row in json.loads(questions.read_bytes())}
    gold_66 = json.loads(gold.read_bytes())
    by_id = {f"TA-{i:02}": {"turns": records[f"TA-{i:02}"], "gold": row["gold"]}
             for i, row in enumerate(gold_66, 1)}
    before = json.loads(archived.read_bytes())
    prior_module = MODULE.with_name("semantic-content-01")
    sys.path.insert(0, str(prior_module / "tools"))
    old = module_at("original_sc01_exam_scorer", prior_module / "tools/evaluate.py")
    sys.path.insert(0, str(MODULE))
    from scv2.teacher import FRAMES_BY_KEY
    surfaces = {key: item.forms for key, item in FRAMES_BY_KEY.items()}
    new = {row["id"]: row["turns"] for row in read_lines(new_answers)}
    if new.keys() != records.keys():
        raise ValueError("original questions missing from new arm")
    exact, summary = {}, {}
    for name, responses in (("SC01", before["BEFORE_SC01"]), ("SC02", before["AFTER_SC02"]), ("V2", new)):
        marks, status, failures, correct_ids = Counter(), Counter(), Counter(), []
        for key, gold in by_id.items():
            item = responses[key][0]
            if name == "V2":
                graph, text = item.get("graph"), records[key][0]
                adapted = {"semantic_ir": legacy_tree(graph, surfaces, text), "status": item["status"],
                           "trace": {"speech_act": "QUESTION" if (graph or {}).get("operator") == "question" else "ASSERT"}}
            else:
                adapted = item["response"]
            status[adapted["status"]] += 1
            fields = old.score_sentence(gold, adapted)
            verdict = adapted["status"] == "RESOLVED" and all(fields.values())
            if verdict:
                correct_ids.append(key)
            elif adapted["status"] == "RESOLVED":
                failures["resolved_wrong"] += 1
            for field, correct in fields.items():
                marks[field + "_eligible"] += 1
                marks[field + "_correct"] += correct
        exact[name] = set(correct_ids)
        summary[name] = {"denominator": len(by_id), "exact": len(correct_ids), "status": dict(status),
                         "failures": dict(failures), "correct_ids": correct_ids,
                         "field_checks": dict(marks)}
    summary["paired_v2_vs_sc02"] = {"wins": sorted(exact["V2"] - exact["SC02"]),
                                  "losses": sorted(exact["SC02"] - exact["V2"])}
    metrics = {"authentic_66": summary, "historic_input_sha256": file_sha(questions),
               "old_archive_sha256": file_sha(archived),
               "new_archive_sha256": file_sha(new_answers), "documents": len(records),
               "turns": sum(map(len, records.values())), "documents_by_arm": {},
               "score_projection": "Original scorer. V2 actual predicate aliases occurring in text, canonical roles projected by name; operator/speech preserved. Same raw input and same 66 gold fields. Coverage status for other schemas only."}
    for label, data in (("SC01", before["BEFORE_SC01"]), ("SC02", before["AFTER_SC02"]), ("V2", new)):
        counters = Counter()
        for key, values in data.items():
            family = "UD" if key.startswith("GSDSIMP-") else "TA" if key.startswith("TA-") else "DIALOGUE" if key.startswith("DLG-") else "PROJECT"
            counters[family + "_documents"] += 1
            for item in values:
                state = item.get("response", item)["status"]
                counters[family + "_turn_" + state] += 1
        metrics["documents_by_arm"][label] = dict(counters)
    with out.open("x", encoding="utf-8") as handle:
        json.dump(metrics, handle, ensure_ascii=False, indent=2)
    return metrics


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("prepare", "score"))
    parser.add_argument("--project", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--answers", type=Path)
    args = parser.parse_args()
    if args.mode == "prepare":
        print(json.dumps(prepare(args.project.resolve(), args.out), ensure_ascii=False))
    elif args.answers is None:
        parser.error("--answers is required to score")
    else:
        result = score(args.project.resolve(), args.answers, args.out)
        print(json.dumps(result["authentic_66"], ensure_ascii=False))


if __name__ == "__main__":
    main()
