"""Codex, 2026-12-03. Run matched FDA counterfactuals only on previously exposed development."""
from argparse import ArgumentParser
from collections import Counter
from gzip import open as gzip_open
from itertools import groupby
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from stcn.io import TASK, digest, line, local_assets, read, rows, save, sha
from stcn.runtime import open_runtime, predict
from stcn.lexical import Lexicon
from grade import scores


def merged(row):
    tokens = row["tokens"]
    for i,(left,right) in enumerate(zip(tokens,tokens[1:])):
        if left["end"]==right["start"] and all(x.isalnum() for x in left["text"]+right["text"]):
            m = dict(left,text=left["text"]+right["text"],end=right["end"])
            return dict(row,tokens=[*tokens[:i],m,*tokens[i+2:]])
    return None


def wrong_pos(row):
    # Wrong POS on all lexical tokens suppresses licensed anchors but leaves raw coordinates.
    tokens=[token | {"pos":"NOUN"} for token in row["tokens"]]
    return row | {"arm":"C","tokens":tokens}


def public_summary(p):
    exam=p.get("prediction",{})
    return {"status":exam.get("status"),"graph":exam.get("graph"),"top1":exam.get("top1"),
            "answer":exam.get("answer"),"state":exam.get("state"),
            "retained":[r.get("graph") for r in exam.get("retained",())],"phrase":p.get("phrase"),
            "realization":p.get("realization"),"syntax_status":p.get("forest",{}).get("status"),
            "roles":p.get("bridge",{}).get("graph_sha256",())}


def cases(inputs, refs, snapshot):
    prompts={row["id"]:row for row in rows(inputs)}
    labels={row["id"]:row for row in rows(refs)}
    grade={x["id"]:x["counts"] for x in rows(snapshot)}
    groups={True:[],False:[]}
    for key, row in sorted(prompts.items(),key=lambda item:digest(item[0])):
        old=grade[key]
        if old.get("semantic_cases") and merged(row):
            groups[bool(old["strict_semantic"])].append(row)
    return [(row,labels[row["id"]],positive) for positive,limit in [(False,60),(True,30)] for row in groups[positive][:limit]]


def run(args):
    agenda=cases(args.inputs,args.refs,args.prior_grade)
    if len(agenda)!=90:
        raise ValueError("Required failure/success diagnostic cohort is not available")
    sys.path.insert(0,str(args.build/"failure-diagnosis-02/worktree/research/failure-diagnosis-02"))
    from fda2.causal import Trial, assess
    args.out.mkdir(parents=True,exist_ok=False)
    tally=Counter()
    with open_runtime(local_assets(args.build)) as (engine,assets,upstream,network), gzip_open(
        args.out/"SHOT.private.jsonl.gz","xt",encoding="utf8",newline="\n") as stream:
        lex=Lexicon(engine=engine,ud_index=args.ud_index)
        for natural,ref,old_pass in agenda:
            wrong=merged(natural)
            arms={"baseline":wrong,"treatment":natural,"sham":dict(wrong),"restore":dict(wrong),"negative":wrong_pos(natural)}
            baked, trials = {},[]
            tally["prior_success" if old_pass else "prior_failure"]+=1
            invariant={"raw":natural["text"],"assets":assets,"upstream":upstream,"budget":2048,
                       "beam":16,"reference_sha256":digest(ref),"states":"fresh session per invocation"}
            for name,row in arms.items():
                result=predict(row,engine,lex,mode="targeted",assets=assets,upstream=upstream)
                measured=scores(result,ref)
                proof=public_summary(result)
                evidence=digest([name,row["id"],result.get("functional_sha256"),result.get("observation")])
                trials.append(Trial.observed(name,invariant,proof,evidence,
                              target=bool(measured["strict_semantic"]),
                              safe=not(measured["verified_writes"] or measured["external_actions"])))
                baked[name]={"scores":measured,"functional_graphs":proof,"actual_link":result.get("observation"),
                             "boundary_receipt":result.get("bridge")}
            decision=assess(*trials,cause="CONSTRAINT_OR_TYPE_FAILURE",local=True,
                            definition="same raw text and compatible development graph with exact teacher token coverage")
            tally[decision["grade"]]+=1
            tally["exact_sham"]+=trials[0].output_sha256==trials[2].output_sha256
            tally["exact_restore"]+=trials[0].output_sha256==trials[3].output_sha256
            tally["wrong_boundary_changed"]+=trials[0].output_sha256!=trials[1].output_sha256
            tally["no_natural_target_in_observed_domain"]+=not trials[1].target
            tally["native_candidates"]+=bool(baked["treatment"]["functional_graphs"]["roles"])
            if decision["grade"]=="HYPOTHESIS":
                tally["unresolved"]+=1
            line(stream,{"id":natural["id"],"historical_success_stratum":old_pass,"decision":decision,"actual":baked})
        if network:
            raise ValueError("FDA study observed socket attempts")
    receipt={"counts":tally,"runs":len(agenda)*5,"case_trace_sha256":sha(args.out/"SHOT.private.jsonl.gz"),
             "method":"development-only; baseline merges two adjacent same-text word tokens; treatment restores licensed tokenization",
             "limits":"Effects are local to tested boundary intervention; false silence and alternative parse routes remain unresolved. Negative supplies a wrong POS diagnostic separately."}
    save(args.out/"CAUSAL_RECEIPT.json",receipt)
    print(dict(tally))


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    for field in ("build","inputs","refs","prior-grade","ud-index","out"):
        p.add_argument("--"+field,type=Path,required=True)
    run(p.parse_args())
