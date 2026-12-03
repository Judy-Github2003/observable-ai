"""Codex, 2026-12-03. Refit the inherited boundary lattice on SSE development only."""
from argparse import ArgumentParser
from collections import Counter
from gzip import open as gzip_open
from hashlib import sha256
from pathlib import Path
import importlib.util
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sse.assets import PARENT,digest,open_student,rows,save,sha
from sse.runtime import aligned
from stcn.io import line


def select_group(case):
    return case.get("source_group") or case.get("family") or case["id"]


def metrics(data, lex, weights, domain, objective, *, file=None):
    counts=Counter()
    gradient=Counter()
    loss_sum=0.
    for example in data:
        want=aligned(example["text"],example["tokens"])
        paths, labels=domain(example["text"],want,lex,weights,12)
        counts["cases"]+=1
        counts["correct_top1"]+=bool(labels and labels[0])
        counts["represented"]+=any(labels)
        a={token["end"] for token in want[:-1]}
        b={token["end"] for token in paths[0]["tokens"][:-1]} if paths else set()
        counts.update(matched=len(a&b), reference=len(a), predicted=len(b))
        local=objective(paths,labels) if paths else None
        if local:
            loss, grad=local
            loss_sum+=loss
            gradient.update(grad)
            counts["supervised_nonzero"]+=bool(grad)
        else:
            loss,grad=None,{}
        if file:
            line(file,{"id":example["id"],"domain_signature":digest([p["features"] for p in paths]),
                       "candidate_scores":[p["score"] for p in paths],
                       "positives":[i for i,p in enumerate(labels) if p],"loss":loss,"gradient":grad})
    n=counts["represented"]
    return {"counts":counts,"mean_nll":loss_sum/n if n else None,
            "boundary_f1":2*counts["matched"]/(counts["reference"]+counts["predicted"])}, (
                {k:v/n for k,v in gradient.items() if abs(v)>1e-12} if n else {})


def main():
    p=ArgumentParser(description=__doc__)
    for arg in ("build","input","reference","out"):
        p.add_argument("--"+arg,type=Path,required=True)
    a=p.parse_args()
    train_src=PARENT/"tools/learn_segmentation.py"
    spec=importlib.util.spec_from_file_location("frozen_boundary_objective",train_src)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    data=list(rows(a.input))
    labels={r["id"]:r for r in rows(a.reference)}
    data=[r | {"family":labels[r["id"]]["family"]} for r in data]
    def family_order(family):
        return sha256(("SSE01-seg-development-v1/"+family).encode()).hexdigest()
    families=sorted({select_group(r) for r in data},key=family_order)
    validation=frozenset(families[::4])
    a.out.mkdir(parents=True)
    train=[r for r in data if select_group(r) not in validation]
    tune=[r for r in data if select_group(r) in validation]
    stages=[]
    with open_student(a.build) as (lex, inherited, meta):
        from sl01.params import SparseAdaGrad
        optimizer=SparseAdaGrad(lr=.17,l2=.035,bound=.75)
        def run(ds,w,fp=None):
            return metrics(ds,lex,w,module.domain,module.objective,file=fp)
        baseline,_=run(tune,inherited)
        model=inherited
        candidates=[(baseline["boundary_f1"],0,inherited)]
        for i in range(1,4):
            with gzip_open(a.out/f"round{i}.samples.jsonl.gz","xt",encoding="utf8") as stream:
                before,grad=run(train,model,stream)
            update=optimizer.update(grad) if grad else []
            model=inherited|{k:inherited.get(k,0.)+v for k,v in optimizer.weights.items()}
            after,_=run(tune,model)
            candidates.append((after["boundary_f1"],i,model))
            stages.append({"round":i,"train":before,"development_holdout":after,"touched":update,
                           "model_sha256":digest(model),"optimizer":optimizer.snapshot(),
                           "sample_sha256":sha(a.out/f"round{i}.samples.jsonl.gz")})
        fit=max(candidates,key=lambda c:(c[0],-c[1]))
        restored,_=run(tune,inherited.copy())
        if restored!=baseline or meta["network_attempts"]:
            raise RuntimeError("restoration or socket checks failed")
        payload={"status":"APPLIED" if fit[1] else "RETAINED_INHERITED","selected_round":fit[1],
                 "baseline":baseline,"restored":restored,"rounds":stages,
                 "objective_sha256":sha(train_src),"input_sha256":sha(a.input),
                 "training_source":"Only development, partition by fine family; no sealed gold",
                 "family_split":{"train":len(families)-len(validation),"holdout":len(validation)},
                 "model_sha256":digest(fit[2])}
        save(a.out/"SEGMENTATION_WEIGHTS.json",fit[2])
        save(a.out/"LEARNING.json",payload)


if __name__=="__main__":
    main()
