"""Codex, 2026-12-03. Learn independent UPOS from pinned train and tune on SSE-02 development only."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from gzip import open as gzip_open
from hashlib import file_digest
from importlib.util import module_from_spec, spec_from_file_location
from math import log, sqrt
from pathlib import Path
from random import Random
from time import perf_counter
import json
import sys
import unicodedata

ROOT=Path(__file__).resolve().parents[1]
RESEARCH=ROOT.parent
sys.path[:0]=[str(ROOT), str(RESEARCH/"standard-chinese-01"), str(RESEARCH/"standard-chinese-01r")]

from sse02.pos import POS_VERSION, UPOS, PosModel, _probabilities, parameter, stable_digest
from sse.assets import LexicalOverlay
from stcn.lexical import Lexicon
from sse.runtime import aligned, token_view

TRAIN="nlp-foundation-01/syntax-refetch/ud-gsdsimp-r2.17"
SOURCE="https://github.com/UniversalDependencies/UD_Chinese-GSDSimp/tree/r2.17"
TRAIN_SHA256="956636fe612a1166e8b19e7413fee2e73d68231aca2f0455be2c616b947d629d"
LICENSE_SHA256="899b1804a12ebc090b96339614eede1b64b686721b650a71430b55b5235f7f79"
SEED=469201


def checksum(path):
    with path.open("rb") as f:
        return file_digest(f,"sha256").hexdigest()


def dump(path, obj, compact=False):
    with path.open("x",encoding="utf8",newline="\n") as f:
        json.dump(obj,f,ensure_ascii=False,allow_nan=False,sort_keys=True,
                  separators=(",",":") if compact else None,indent=None if compact else 2)
        f.write("\n")


def rows(path):
    with path.open(encoding="utf-8-sig") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def load_native(path):
    spec=spec_from_file_location("_sse02_frozen_ud_reader",RESEARCH/"standard-chinese-01/tools/lex_assets.py")
    module=module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.parse(path),module.align


def clean(text):
    return "".join(ch for ch in unicodedata.normalize("NFC",text)
                   if not ch.isspace() and not unicodedata.category(ch).startswith("P"))


def generate(path):
    received, issues=0,Counter()
    text_cache=set()
    full=defaultdict(Counter)
    subsets=[defaultdict(Counter) for _ in range(4)]
    samples=[]
    native=Counter()
    tags=Counter()
    source,align=load_native(path)
    for ident,text,tokens in source:
        received+=1
        joined=clean(text)
        if not joined or joined in text_cache:
            issues["duplicate_or_empty_normalized_text"]+=1
            continue
        a=align(text,tokens)
        if a is None:
            issues["unaligned_sentence"]+=1
            continue
        if any(t["pos"] not in UPOS for t in a):
            issues["unknown_source_tag"]+=1
            continue
        text_cache.add(joined)
        marker=stable_digest([joined])
        fold=int(marker[:4],16)%len(subsets)
        labels=[]
        for t in a:
            word=t["text"]
            tag=t["pos"]
            tags[tag]+=1
            native[t["xpos"]+"\x1f"+tag]+=1
            full[word][tag]+=1
            subsets[fold][word][tag]+=1
            labels.append(tag)
        samples.append((stable_digest([ident,text]),fold,
                        [{k:v for k,v in t.items() if k in {"id","text","start","end"}} for t in a],labels))
    inventory={"path":path.name,"source":SOURCE,"split":"TRAIN","licence":"CC-BY-SA-4.0 (UD annotations)",
               "text_rights_scope":"Underlying source text kept local. Project distributes reproduction code and numeric receipts.",
               "bytes":path.stat().st_size,"sha256":checksum(path),"raw_sentences":received,
               "effective_sentences":len(samples),"tokens":sum(tags.values()),"distinct_forms":len(full),
               "ambiguous_forms":sum(len(tags)>1 for tags in full.values()),"native_tag_pairs":native,
               "normalized_tag_counts":tags,"exclusions":issues,
               "lexical_candidate_folds":dict(Counter(fold for _,fold,*_ in samples))}
    return samples,full,subsets,inventory,text_cache


def prepare(samples, full, subsets):
    base=LexicalOverlay(Lexicon())
    dictionaries={}
    for index,fold in enumerate(subsets):
        counts={word: pos - fold.get(word,Counter()) for word,pos in full.items()}
        dictionaries[index]=PosModel(counts)
    cache={}
    result=[]
    for ident,fold,tokens,gold in samples:
        derived=[]
        for raw in tokens:
            word=raw["text"]
            if word not in cache:
                cache[word]=base.lookup(word)
            derived.append(token_view(base.annotated(raw,cache[word])))
        contexts=dictionaries[fold].design(derived)
        result.append((ident, contexts,gold))
    return result,base


def tune_panel(inputs,references,lex,train_texts):
    ref={r["id"]:r for r in rows(references)}
    seen=set()
    result=[]
    exclusions=Counter()
    for case in rows(inputs):
        ident=case["id"]
        if ident in seen or ident not in ref:
            raise ValueError("unpairable tuning reference")
        seen.add(ident)
        if clean(case["text"]) in train_texts:
            exclusions["exact_train_overlap"]+=1
            continue
        toks=aligned(case["text"],case["tokens"])
        gold=ref[ident]["pos"]
        if len(toks)!=len(gold):
            exclusions["unaligned_reference_count"]+=1
            continue
        result.append((ident,[token_view(t) for t in lex.annotate(toks)],gold))
    if seen!=ref.keys() or not result:
        raise ValueError("tune input and reference sets differ")
    return result,exclusions


def objective(logits, features, label, gradient):
    assert label in logits
    probabilities=_probabilities(logits)
    probability=probabilities[label]
    coefficient_l2=sum((p-(tag==label))**2 for tag,p in probabilities.items())
    for tag,p in probabilities.items():
        delta=p-(tag==label)
        if delta:
            for feat in features:
                gradient[parameter(tag,feat)]+=delta
    return -log(max(probability,1e-15)),sqrt(len(features)*coefficient_l2)


def train_epoch(ordinal, samples, optimizer, out, batch_sentences=48):
    started=perf_counter()
    order=list(range(len(samples)))
    Random(SEED+ordinal).shuffle(order)
    stats=Counter()
    grad=Counter()
    updated=set()
    update_count=0
    loss=0.
    snapshots=[]
    model=PosModel(weights=optimizer.weights)

    def flush(index):
        nonlocal update_count
        evidence = {key:value/max(1,update_count) for key,value in grad.items()} if update_count else {}
        if evidence:
            changed=optimizer.update(evidence)
            updated.update(key for key,*_ in changed)
            snapshots.append({"batch_end":index,"supervised_tokens":update_count,"optimizer_step":optimizer.step,
                              "gradient_l2":sqrt(sum(value*value for value in evidence.values())),
                              "examples":changed[:8],"n_parameters_updated":len(changed)})
        grad.clear()
        update_count=0
        model.weights=optimizer.weights

    sample_file=out/f"POS_EPOCH_{ordinal}.samples.jsonl.gz"
    with gzip_open(sample_file,"wt",encoding="utf8",newline="\n",compresslevel=4) as stream:
        for i,case in enumerate(order,1):
            ident,contexts,gold=samples[case]
            records=[]
            for j,(view,label) in enumerate(zip(contexts,gold,strict=True)):
                stats["total"]+=1
                stats["sourced_gold"]+=label in view.provenance
                stats["absent_or_provisional"]+=label not in view.provenance and label!="X"
                if label not in view.prior:
                    stats["not_in_domain"]+=1
                    records.append([j,label,"ABSENT_DOMAIN",None,None])
                    continue
                logits=model.logits(view)
                local,norm=objective(logits,view.features,label,grad)
                loss+=local
                update_count+=1
                stats["domain"]+=1
                stats["informative"]+=bool(norm)
                stats["correct_top1"]+=max(logits,key=logits.get)==label
                records.append([j,label,"SUPERVISED" if norm else "ZERO_GRADIENT",round(local,9),round(norm,9)])
            stream.write(json.dumps([ident,records],ensure_ascii=False,separators=(",",":"))+"\n")
            if i%batch_sentences==0:
                flush(i)
        flush(len(samples))
    return {"epoch":ordinal,"observed_tokens":stats,"mean_training_loss":loss/stats["domain"],
            "sample_sha256":checksum(sample_file),"update_batches":snapshots,"changed_parameters":len(updated),
            "model_weights_sha256":stable_digest(optimizer.weights),"seconds":perf_counter()-started}


def measure(panel,model,mode, *, record=False):
    all_counts=Counter()
    by_pos=defaultdict(Counter)
    by_frequency=defaultdict(Counter)
    bins=[Counter() for _ in range(10)]
    decisions=[]
    for ident,toks,gold in panel:
        predicted=model.analyze(toks,mode=mode)
        for i,(t,label) in enumerate(zip(predicted,gold,strict=True)):
            alternatives={label} if isinstance(label,str) else set(label or ())
            if not alternatives or alternatives=={"X"}:
                all_counts["reference_unknown_or_unlabeled"]+=1
                continue
            active=set(t["pos_candidates"])-{"X"}
            correctness=t["pos_contextual"] in alternatives
            confidence=t["pos_context_confidence"]
            count=t["pos_frequency_train"]
            band="unseen" if not count else "low" if count<6 else "medium" if count<31 else "high"
            n=Counter(total=1, candidate_recall=bool(active & alternatives), correct=correctness,
                      any_selection=t["pos_contextual"]!="X", explicit_unknown=t["pos_unresolved"])
            all_counts.update(n)
            by_frequency[band].update(n)
            by_frequency["poly_pos" if len(active)>1 else "single_or_unknown"].update(n)
            by_pos["|".join(sorted(alternatives))].update(n)
            bins[min(int(confidence*10),9)].update(total=1,correct=correctness,confidence_sum=confidence)
            if record:
                decisions.append([ident,i,correctness,t["pos_contextual"],round(confidence,5)])
    n=all_counts["total"]
    if not n:
        raise ValueError("unscorable POS reference")
    return {"sample_tokens":all_counts,"candidate_recall":all_counts["candidate_recall"]/n,
            "top1":all_counts["correct"]/n,"selection_coverage":all_counts["any_selection"]/n,
            "ece_10_bin":sum(abs(b["correct"]-b["confidence_sum"]) for b in bins)/n,
            "calibration_bins":bins,"by_pos":by_pos,"by_frequency":by_frequency,
            "selection_sha256":stable_digest(decisions) if record else None},decisions


def main():
    parser=ArgumentParser(description=__doc__)
    for name in ("build","tuning","tuning-reference","out"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--epochs",type=int,default=3,choices=range(2,5))
    args=parser.parse_args()
    args.out.mkdir(parents=True)
    start=perf_counter()
    train=args.build/TRAIN/"zh_gsdsimp-ud-train.conllu"
    licence=train.with_name("LICENSE.txt")
    if checksum(train)!=TRAIN_SHA256 or checksum(licence)!=LICENSE_SHA256:
        raise ValueError("unexpected training/license bytes")
    optimizer_source=args.build/"semantic-learning-02/ref-fda/frozen/research/semantic-learning-01"
    sys.path.insert(0,str(optimizer_source))
    from sl01.params import SparseAdaGrad
    samples,full,subsets,inventory,train_texts=generate(train)
    prepared,lex=prepare(samples,full,subsets)
    tune,tuning_exclusions=tune_panel(args.tuning,args.tuning_reference,lex,train_texts)
    base=PosModel(full)
    manifest={"training_sha256":TRAIN_SHA256,"license_sha256":LICENSE_SHA256,"source":SOURCE,
              "weights_origin":"Inherited EBP SparseAdaGrad; local independent POS cross entropy",
              "tuning_inputs_sha256":checksum(args.tuning),"tuning_references_sha256":checksum(args.tuning_reference),
              "candidate_occlusion":"4-fold train-only lexical counts excluding the labeled sentence fold",
              "dataset_seed":SEED,"semantics_approval":False}
    baseline,before=measure(tune,base,"dictionary",record=True)
    untuned,untrained=measure(tune,base,"untuned",record=True)
    optimizer=SparseAdaGrad(lr=.075,l2=.001,bound=3.0)
    optim_untuned=optimizer.snapshot()
    dump(args.out/"POS_UNTRAINED.json",base.checkpoint(),compact=True)
    runs=[]
    selected=None
    for ordinal in range(1,args.epochs+1):
        epoch=train_epoch(ordinal,prepared,optimizer,args.out)
        weights=dict(optimizer.weights)
        model=PosModel(full,weights,manifest=manifest | {"selected_epoch":ordinal})
        raw,_=measure(tune,model,"trained")
        epoch["tuning"]=raw
        runs.append(epoch)
        dump(args.out/f"POS_EPOCH_{ordinal}.receipt.json",epoch)
        candidate=(raw["top1"],-ordinal,weights,optimizer.snapshot())
        if selected is None or candidate[:2]>selected[:2]:
            selected=candidate
    accuracy,negative_epoch,weights,checkpoint=selected
    calibrated=[]
    for temp in (0.8,1.0,1.25,1.6):
        for cutoff in (0.52,0.58,0.68):
            model=PosModel(full,weights,temperature=temp,unknown_cutoff=cutoff)
            response,_=measure(tune,model,"trained")
            calibrated.append((response["top1"],-response["ece_10_bin"],-abs(temp-1),temp,cutoff))
    _,_,_,temp,cutoff=max(calibrated)
    latest=PosModel(full,weights,temperature=temp,unknown_cutoff=cutoff,
                    manifest=manifest | {"selected_epoch":-negative_epoch,"calibration":"fixed authored tuning only"})
    dump(args.out/"POS_WEIGHTS.json", latest.checkpoint(), compact=True)
    dump(args.out/"POS_OPTIMIZER.json", checkpoint, compact=True)
    final,after=measure(tune,PosModel.load(args.out/"POS_WEIGHTS.json"),"trained",record=True)
    reverted_weights=SparseAdaGrad.restore(optim_untuned)
    restored_weights=SparseAdaGrad.restore(checkpoint)
    reverted=reverted_weights.weights=={} and measure(tune,PosModel.load(args.out/"POS_UNTRAINED.json"),
                                                       "untuned",record=True)[0]==untuned
    restored=(restored_weights.weights==weights and measure(tune,latest,"trained",record=True)[0]==final)
    matrix=Counter((str(o[2]).lower()+"->"+str(n[2]).lower()) for o,n in zip(untrained,after,strict=True))
    dictionary_matrix=Counter((str(o[2]).lower()+"->"+str(n[2]).lower()) for o,n in zip(before,after,strict=True))
    report={"version":POS_VERSION,"inventory":inventory,"manifest":manifest,"tuning_count":len(tune),
            "tuning_excluded":tuning_exclusions,"tuning_scope":"authored prompts, seed+train-count lookup; live sidecar measured separately",
            "dictionary":baseline,"untuned":untuned,"trained":final,"selected_epoch":-negative_epoch,
            "temperature":temp,"unknown_cutoff":cutoff,"calibration_trials":calibrated,"exact_reverted":reverted,
            "exact_restored":restored,"paired_untuned_to_trained":matrix,"paired_dictionary_to_trained":dictionary_matrix,
            "rounds":[{k:v for k,v in e.items() if k!="update_batches"} | {"update_batches":len(e["update_batches"])} for e in runs],
            "seconds":perf_counter()-start,"model_sha256":checksum(args.out/"POS_WEIGHTS.json"),
            "optimizer_sha256":checksum(args.out/"POS_OPTIMIZER.json")}
    if not reverted or not restored:
        raise ValueError("POS rollback/restoration changed results")
    dump(args.out/"POS_LEARNING.json",report)
    print(json.dumps({k:report[k] for k in ("selected_epoch","seconds","paired_untuned_to_trained","exact_reverted","exact_restored")},ensure_ascii=False))


if __name__=="__main__":
    main()
