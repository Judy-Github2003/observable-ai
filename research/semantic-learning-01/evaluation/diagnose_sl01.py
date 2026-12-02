"""Codex, 2026-12-02. Report aggregate failure stages from already frozen predictions."""
from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
import sys

from replay_sl01 import digest,json_lines
from score_frozen import answer_result,facets,observed_spans,structural_full


def premises(path):
    attempts=path.get("trace",{}).get("memory",{}).get("assertion_attempts",())
    return tuple(step for case in attempts for step in case.get("asserted_paths",()) if step.get("outcome")=="APPLIED")


def literal_events(tree, predicate, args):
    if isinstance(tree,dict):
        if tree.get("predicate")==predicate and args<=set(tree.get("roles",{})):
            yield tree
        for child in (*tree.get("args",()),*tree.get("roles",{}).values()):
            yield from literal_events(child,predicate,args)


def outcomes(candidate, gold, old_score, fold):
    tally=Counter()
    qa_tally=Counter()
    for case in candidate:
        ref=gold[case["id"]]["reference"]
        history=[]
        for standards, predicted in zip(ref.get("turns",[ref]),case["turns"],strict=True):
            graph=standards.get("graph")
            if graph and standards.get("legacy_projection",True):
                tally["strict_turns"]+=1
                expected=facets(graph,fold,old_score.normalize_operator)
                accepted=predicted["accepted"]
                top=predicted["top1"]
                pool=predicted["generated"]
                kept=any(old_score.full(graph,item) for item in predicted["retained"])
                traced=any(old_score.full(graph,item) for item in pool)
                first=old_score.full(graph,top)
                if not traced:
                    tally["correct_complete_root_not_seen"]+=1
                    presents=[facets(item,fold,old_score.normalize_operator) for item in pool]
                    want=expected["predicates"]
                    if not any(want&p["predicates"] for p in presents):
                        tally["missing_root_and_no_expected_predicate_at_gold_path_in_generated_roots"]+=1
                    else:
                        tally["missing_root_but_some_expected_predicate_at_gold_path_in_generated_roots"]+=1
                elif not kept:
                    tally["correct_root_lost_after_generation"]+=1
                elif not first:
                    tally["correct_root_retained_but_not_first"]+=1
                elif not accepted:
                    tally["correct_first_abstained"]+=1
                else:
                    tally["correct_accepted"]+=1
                tally["all_graphs_nonempty_generated"]+=bool(pool)
                tally["all_graphs_nonempty_retained"]+=bool(predicted["retained"])
                tally["trace_has_predicate_anchor"]+=bool(observed_spans(predicted.get("trace"),predicate_only=True))
                tally["accepted_wrong_with_correct_retained"]+=accepted and not first and kept
                tally["accepted_wrong_without_correct_retained"]+=accepted and not first and not kept
            question=standards.get("answer",{})
            if question.get("mode")=="last_location":
                qa_tally["answerable"]+=1
                query=predicted["trace"]["memory"]["question"]
                options=predicted["retained"]
                applied=[step for view in history for step in premises(view)]
                recognized=any(option.get("operator")=="question" for option in options)
                location_question=any(
                    option.get("operator")=="question" and any(literal_events(option,"located",{"theme","location"}))
                    for option in options)
                executed=bool(query.get("hypotheses"))
                qa_tally["query_status/"+query["status"]]+=1
                qa_tally["has_explicit_question_candidate"]+=recognized
                qa_tally["has_location_question_candidate"]+=location_question
                qa_tally["memory_query_execution_hypotheses_nonempty"]+=executed
                qa_tally["memory_query_with_returned_value"]+=any(bool(h.get("values")) for h in query["hypotheses"])
                qa_tally["any_prior_premise_or_event_applied"]+=bool(applied)
                qa_tally["any_prior_location_projection_attempt_applied"]+=any(
                    step.get("frame") in ("located","place","contain") for step in applied)
                qa_tally["answer_with_correct_terminal_location"]+=answer_result(question,predicted.get("answer"),fold)[1]
                # A structured question and an admissible memory assertion can fail independently.
                qa_tally["joint/query_candidate="+str(recognized)+":premise_applied="+str(bool(applied))]+=1
            history.append(predicted)
    return {"strict_graph":dict(tally),"answerable_dialogue":dict(qa_tally)}


def main():
    p=ArgumentParser(description=__doc__)
    for name in ("custody","legacy-benchmark","output"):
        p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--arm",action="append",required=True)
    args=p.parse_args()
    sys.path.insert(0,str(args.legacy_benchmark.resolve(strict=True)))
    import score as old_score
    from freeze import fold

    file=args.custody/"references.jsonl"
    master=json.loads((args.custody/"PUBLIC_CUSTODY.json").read_bytes())
    if digest(file)!=master["hashes"]["references.jsonl"]:
        raise ValueError("Frozen reference mismatch")
    references={r["id"]:r for r in json_lines(file)}
    summaries={}
    for arm in args.arm:
        name,path=arm.split("=",1)
        path=Path(path)
        observations=list(json_lines(path))
        receipt=json.loads(path.with_suffix(".run.json").read_bytes())
        if receipt["answer_sha256"]!=digest(path) or receipt["input_sha256"]!=master["hashes"]["inputs.jsonl"]:
            raise ValueError("Frozen replay mismatch")
        if len(observations)!=len(references) or {row["id"] for row in observations}!=set(references):
            raise ValueError("Frozen diagnosis membership mismatch")
        summaries[name]=outcomes(observations,references,old_score,fold)
    with args.output.open("x",encoding="utf-8") as stream:
        json.dump({"conditional_on_frozen_case_structure":True,"scope":
                   "Earliest observed gate in replay, not cause in isolation. Phrase/word content remains private.",
                   "arms":summaries},stream,indent=2,ensure_ascii=False)
        stream.write("\n")
    print(json.dumps(summaries,ensure_ascii=False))


if __name__=="__main__":
    main()
