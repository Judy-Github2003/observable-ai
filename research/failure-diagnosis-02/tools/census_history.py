"""Codex, 2026-12-02. Join historical references to confirmed frozen/runtime observations."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from gzip import open as gzip_open
from hashlib import sha256
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from fda2.census import compare_functional, first_boundary, locate, rows, sha


EXPECTED = {"sealed":650,"FDA1242":1242,"challenge600":600,"ss02":810,"development":5054}


def save(path, obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")


def grades(path, arm="E3", meta=None):
    if meta:
        pin=json.loads(meta.read_bytes())["case_output_sha256"]
        if sha(path)!=pin:
            raise ValueError(f"Frozen grades receipt mismatch: {path}")
    signature=sha(path)
    results={}
    for i,row in enumerate(rows(path),1):
        if row.get("arm",arm)!=arm:
            continue
        results[row["id"]]=(row["score"],{"path":str(path),"line":i,"sha256":signature})
    return results


def prior_paths(build, label):
    prior=build/"semantic-learning-02/private"
    final=prior/"final-replays"
    if label=="sealed":
        return {
            "input":prior/"release-E3/predict-only/inputs.jsonl",
            "reference":prior/"release-E3/grading-only/references.jsonl",
            "old":final.glob("sealed-ABCD-*.jsonl.gz"),
            "stock":final.glob("sealed-stock-*.jsonl.gz"),
            "grades":"SEALED_SCORE",
        }
    if label=="development":
        return {"input":prior/"corpus-expanded/prompts.jsonl",
                "reference":prior/"corpus-expanded/labels.jsonl",
                "old":prior.glob("training/r3/shard-*.jsonl.gz"),
                "e0":prior.glob("training/r0/shard-*.jsonl.gz"),
                "epoch":prior/"training/epoch4.private-cases.jsonl"}
    refs={
        "FDA1242":build/"semantic-learning-01/private/custody/frozen/references.jsonl",
        "ss02":build/"semantic-solver-02/private/custody/references.jsonl",
        "challenge600":build/"semantic-conversion-02/private/evaluation/legacy-challenge/reference.jsonl",
    }
    return {
        "input":prior/"historical-prompts"/(label+".jsonl"),
        "reference":refs.get(label),
        "old":final.glob(label+"-ABCD-*.jsonl.gz"),
        "e0":prior.glob(f"historical-e0/{label}-[0-9].jsonl.gz"),
        "grades":label.upper()+"_SCORE",
    }


def seen_support(turn):
    support=turn.get("support") or {}
    return bool((support.get("question") or {}).get("hypotheses"))


def targeted_index(build, root, label):
    sealed=label=="sealed"
    name="SEALED_RUNTIME_SUMMARY.private.jsonl" if sealed else "FDA770_RUNTIME_SUMMARY.private.jsonl"
    source=root/name
    signatures={}
    result={}
    if not source.is_file():
        return result
    for row in rows(source):
        folder=(build.parent/row["source"]) if sealed else (root.parent/row["opens_at"])
        path=folder/"provenance.jsonl.gz"
        if path not in signatures:
            digest=sha(path)
            receipt=json.loads((folder/"RECEIPT.json").read_bytes())
            if digest!=receipt["provenance_sha256"]:
                raise ValueError("FDA v2 private evidence receipt differs")
            signatures[path]=digest
        ident=row["case_id"] if sealed else row["id"]
        if ident in result:
            raise ValueError("Duplicate targeted case")
        result[ident]=(row["trace_sha256"],{"path":str(path),"sha256":signatures[path],
                       "line":row["shard_line"] if sealed else row["line"]})
    return result


def collect(build, out, include_sealed=True):
    root=build/"failure-diagnosis-02/private"
    current=root/"census"
    old=build/"semantic-learning-02/private"
    fda=build/"failure-diagnosis-01/private"
    historical=defaultdict(dict)
    selected_groups={"LAYOUT_OBSERVED_NO_EXACT_OVERT_VALUE_ASSIGNMENT_OBSERVED",
                     "PREDICATES_OBSERVED_NO_MATCHING_LAYOUT_OBSERVED",
                     "SOME_EXPECTED_BINDINGS_OBSERVED_NO_CORRECT_ROOT"}
    for path in (fda/"graph/census-pinned/CAUSE_EVIDENCE_GRAPH.jsonl",):
        pin=sha(path)
        for line,row in enumerate(rows(path),1):
            if row.get("arm")!="SL01" and row.get("cohort")=="historical_custody":
                continue
            histor=historical[row["case_id"]]
            if row.get("stage"):
                histor[row["stage"]]={"file":str(path),"sha256":pin,"line":line}
    for path in (fda/"local-historical/CAUSE_EVIDENCE_LOCAL.private.jsonl",
                 fda/"local-challenge/CAUSE_EVIDENCE_LOCAL.private.jsonl"):
        pin=sha(path)
        for line,row in enumerate(rows(path),1):
            frontier=row["failure_frontier"]
            if isinstance(frontier,str):
                historical[row["id"]][frontier]={"file":str(path),"sha256":pin,"line":line}
    legacy17_path=old.parent/"worktree/research/semantic-solver-02/evidence/LEGACY17_FROZEN_A7.json"
    legacy17={x["old_case_id_sha256"] for x in json.loads(legacy17_path.read_bytes())["observations"]}
    group_reports={}
    private=current/"HISTORICAL_INDEX_V3.private.jsonl.gz"
    if private.exists():
        raise FileExistsError(private)
    history_graph=defaultdict(Counter)
    new_refs=defaultdict(Counter)
    field_breaks=defaultdict(Counter)
    coverage=defaultdict(Counter)
    metrics=defaultdict(Counter)
    with gzip_open(private,"xt",encoding="utf-8",newline="\n") as fp:
        def store(row):
            fp.write(json.dumps(row,ensure_ascii=False,separators=(",",":"))+"\n")

        for label,wanted in EXPECTED.items():
            info=prior_paths(build,label)
            inputs=locate([info["input"]])
            reference=info.get("reference")
            keep_lean=lambda row:{key:row[key] for key in ("id","turns","memory")}
            oldnatural=locate(info["old"],receipt=True,project=keep_lean)
            e0=locate(info.get("e0",()),receipt=True,project=keep_lean)
            stock=locate(info.get("stock",()),receipt=True)
            if label=="sealed":
                folders=sorted(root.glob("sealed-targeted-*")) if include_sealed else []
                current_run=locate(folder/"answers.jsonl.gz" for folder in folders)
                targeted=targeted_index(build,root,label) if folders else {}
            else:
                current_run=locate((current/"light").glob(label+"-*.jsonl.gz"),receipt=True)
                targeted=targeted_index(build,root,label) if label=="FDA1242" else {}
            context_matched=locate((current/"light").glob("training-like-*.jsonl.gz"),receipt=True) if label=="development" else {}
            refmap=locate([reference]) if reference and reference.is_file() else {}
            if len(inputs)!=wanted or len(oldnatural)!=wanted:
                raise ValueError(f"Frozen cohort size changed: {label}")
            if info.get("grades"):
                grade=(old/"final-replays")/info["grades"]
                meta=grade.with_suffix(".json")
                keyfile=grade.with_name(grade.name+".private.jsonl")
                if reference and sha(reference)!=json.loads(meta.read_bytes())["reference_sha256"]:
                    raise ValueError(f"Comparator reference SHA differs: {reference}")
                seen=grades(keyfile,meta=meta)
                other=grades(keyfile,arm="stock",meta=meta)
                assert len(seen)==len(other)==wanted
            else:
                seen=grades(info["epoch"])
                other={}
                assert len(seen)==wanted
            if label=="ss02" and reference and not refmap:
                reference=None
            if current_run and current_run.keys()!=inputs.keys():
                raise ValueError(f"Replay case membership changed: {label}")
            group_reports[label]={"expected":wanted,"source":"historical","input_sha256":sha(info["input"]),
                                  "reference_files_indexed":len(refmap),"frozen_grade_indexed":len(seen),
                                  "frozen_grade_stock_indexed":len(other)}
            for ident,(_,inputref) in inputs.items():
                archived,archive_ref=oldnatural[ident]
                fresh,trace_ref=current_run.get(ident,(None,None))
                measures,grade_ref=seen[ident]
                metrics[label].update({k:v for k,v in measures.items()
                                       if isinstance(v,(int,float)) and (k.endswith("_N") or "/loss_sum" not in k)})
                difference=compare_functional(archived,fresh)
                comparable_run, comparable_ref=context_matched.get(ident,(None,None))
                comparable_difference=compare_functional(archived,comparable_run) if comparable_run else None
                turn=(fresh or archived)["turns"][-1]
                if label=="development":
                    if ident.startswith("native_fit/"):
                        group="AS-SRL official train"; semantic="native_local_reference"
                    elif ident.startswith("native_tune/"):
                        group="AS-SRL official dev"; semantic="native_local_reference"
                    else:
                        group="development 4004"; semantic="development_local_and_graph"
                elif measures.get("graph_N"):
                    group=label+" strict graph"
                    semantic="strict_graph"
                elif measures.get("structure_only_N"):
                    group=label+" structure projection only"
                    semantic="structure_projection"
                elif measures.get("question_positive_N"):
                    group=label+" answerable cases"
                    semantic="question_positive"
                elif measures.get("question_negative_N"):
                    group=label+" negative controls"
                    semantic="question_negative"
                else:
                    group=label+" other"
                    semantic="unscored"
                in_legacy17=label=="challenge600" and sha256(ident.encode()).hexdigest() in legacy17
                if in_legacy17:
                    history_graph["challenge 17 retained legacy IDs"].update(measures)
                    coverage["challenge 17 retained legacy IDs"]["total"]+=1
                    coverage["challenge 17 retained legacy IDs"]["new_natural_replayed"]+=bool(fresh)
                coverage[group]["total"]+=1
                coverage[group]["new_natural_replayed"]+=bool(fresh)
                coverage[group]["fresh_same_detailed_lean_projection"]+=bool(fresh and not difference)
                coverage[group]["new_targeted_trace"]+=ident in targeted
                if label=="development":
                    coverage[group]["new_training_context_replayed"]+=bool(comparable_run)
                    coverage[group]["same_in_frozen_training_context"]+=bool(comparable_run and not comparable_difference)
                    if comparable_difference:
                        field_breaks[group+" frozen training context"].update(comparable_difference)
                coverage[group]["archived_e0_replay_available"]+=ident in e0
                coverage[group]["stock_grade_available"]+=ident in other
                if difference:
                    field_breaks[group].update(difference)
                grade_turn=archived["turns"][-1]
                frontier=first_boundary(measures,grade_turn)
                history_graph[group].update({frontier:1})
                if group.startswith("AS-SRL"):
                    new_refs[group].update({key:val for key,val in measures.items() if key.startswith("roles/")})
                old_stage=historical.get(ident) or {}
                selected=sorted(set(old_stage)&selected_groups)
                for stage in selected:
                    coverage[f"{label} FDA-01 prior {stage}"]["total"]+=1
                    coverage[f"{label} FDA-01 prior {stage}"]["new_natural_replayed"]+=bool(fresh)
                    coverage[f"{label} FDA-01 prior {stage}"]["new_targeted_trace"]+=ident in targeted
                evidence={
                    "id":ident,"group":group,"cohort":label,"reference_comparability":semantic,
                    "frontier":frontier,"causal_grade":"UNLOCALIZED","observation_grade":"OBSERVED",
                    "observed_root":bool(turn.get("generated")) if turn.get("generated") is not None else None,
                    "engine_work_used":turn.get("budget"),"observed_query_support":seen_support(turn),
                    "functional_difference":difference,"input":inputref,"archived_prediction":archive_ref,
                    "new_prediction":trace_ref,"frozen_grade":grade_ref,
                    "new_matched_training_config_prediction":comparable_ref,
                    "matched_training_config_diff":comparable_difference,
                    "reference":refmap.get(ident,(None,None))[1],
                    "archived_e0":e0.get(ident,(None,None))[1],
                    "archived_stock":stock.get(ident,(None,None))[1],
                    "archived_stock_grade":other.get(ident,(None,None))[1],
                    "targeted_v2":targeted.get(ident,(None,None))[1],
                    "legacy_partitions":old_stage,
                    "needs_targeted_followup":frontier not in {
                        "STRICT_TARGET_ACCEPTED","CONTROL_PASSED","GROUNDED_ANSWER_MATCH"},
                }
                if ident in targeted:
                    evidence["targeted_v2_sha256"]=targeted[ident][0]
                if in_legacy17:
                    evidence["legacy17_release_index_sha256"]=sha(legacy17_path)
                store(evidence)
        dialog=fda/"dialogue/run03/judge.jsonl"
        old_dialog=old/"d/ABCD_final.jsonl"
        observed=locate([old_dialog]); labels=locate([dialog])
        pressure_file=root/"B5_pressure.jsonl"
        pressure=locate([pressure_file]) if pressure_file.is_file() else {}
        factor_file=root/"B5_factorial_judged.jsonl.gz"
        factors=locate([factor_file]) if factor_file.is_file() else {}
        for ident,(data,result_ref) in observed.items():
            if data["cohort"]!="historical_39":
                continue
            grade=labels.get(ident,(None,None))[1]
            store({"id":ident,"group":"old 39 standalone QA","cohort":"d_final",
                   "reference":grade,"archived_prediction":result_ref,
                   "new_prediction":pressure.get(ident,(None,None))[1],
                   "factorial":factors.get(ident,(None,None))[1],
                   "frontier":"ARCHIVED_MEMORY_DIAGNOSTIC_AVAILABLE","causal_grade":"UNLOCALIZED"})
            coverage["old 39 standalone QA"]["total"]+=1
            coverage["old 39 standalone QA"]["new_pressure_replayed"]+=ident in pressure
        native=old/"r00-native-final/private_replay.jsonl"
        rerun_native=root/"B2_E3.jsonl.gz"
        new_native=locate([rerun_native],key="case_id") if rerun_native.is_file() else {}
        for ident,(_,ref) in locate([native]).items():
            store({"id":ident,"group":"AS-SRL historical factorial","cohort":"native68",
                   "archived_intervention":ref,"new_prediction":new_native.get(ident,(None,None))[1],
                   "frontier":"ARCHIVED_FACTORIAL_AVAILABLE","causal_grade":"SEE_INTERVENTION"})
            coverage["AS-SRL historical factorial"]["total"]+=1
            coverage["AS-SRL historical factorial"]["new_factorial_replayed"]+=ident in new_native
    aggregates={
        "status":"PARTIAL","by_cohort":group_reports,"coverage":coverage,
        "observed_frontiers":history_graph,"reference_funnels":new_refs,
        "frozen_metric_totals":metrics,"functional_mismatch_fields":field_breaks,
        "config_branches":{"natural":"E3 B 2048 and R05 enabled",
                           "frozen_training":"E3 B 768 and R05 disabled, weights numerically identical to E3",
                           "note":"Differences across configurations do not test observation side effects."},
        "evidence_index":{
            "path":str(private.relative_to(build)),"sha256":sha(private),
            "row_count":sum(1 for _ in rows(private)),"access":"local-only restricted by source custody",
        },
        "limits":[
            "Old scoring results remain immutable. New outputs compare to the exact archived per-case functions before grade reuse.",
            "Official native role counts are local references and do not count as strict graph scores.",
            "An observation frontier cannot independently establish a causal root.",
            "Fresh E3 light executions use the original label-free FDA-v1 counters interface. Full v2 targeted replays have a separate denominator.",
        ],
    }
    save(out/"FAILURE_CENSUS.json",aggregates)
    print(json.dumps({"coverage":coverage,"differences":field_breaks},ensure_ascii=False))


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("--build",required=True,type=Path)
    p.add_argument("--out",required=True,type=Path)
    p.add_argument("--without-sealed-target",action="store_true")
    a=p.parse_args()
    collect(a.build,a.out,not a.without_sealed_target)
