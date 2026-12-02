"""Codex, 2026-12-02. Fit explicit weights on actual development candidate lists."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import sha256
from json import dumps
from math import exp, log1p
from pathlib import Path
from random import Random

from replay import digest, records
from loss import loss
from solver02.scoring import DEFAULT_WEIGHTS, MIN_MARGIN, MIN_SCORE, score, walk

NAMES = tuple(DEFAULT_WEIGHTS)
SEED = "ss02-development-v1"


def partition(group):
    bucket = int(sha256((SEED + ":" + group).encode()).hexdigest()[:8], 16) % 100
    return "fit" if bucket < 65 else "tune" if bucket < 83 else "calibration"


def family(ref):
    graph = ref["reference"]["graph"]
    head = graph.get("operator") or graph.get("predicate") or "other"
    return "|".join(str(x) for x in (ref["group"], ref.get("source", "controlled"),
                                     ref.get("stratum", "authored"), head))


def pack(values):
    return tuple(values.get(key,0.) for key in NAMES)


def rank_in_case(case, weights):
    _ident, group, _part, options = case
    ranked = sorted(((score(weights, features), errored) for features, errored in options),
                    key=lambda a: -a[0])
    if not ranked:
        return None
    value, found = ranked[0]
    margin = value-ranked[1][0] if len(ranked)>1 else 2.
    return group, value, margin, found


def pairs_for(cases):
    for _ident, _group, split, options in cases:
        if split != "fit" or len(options) < 2:
            continue
        # Ordered by relative graph error, with a bounded per-input contribution.
        order = sorted(options,key=lambda a:a[1]["loss"])
        comparisons = []
        for good, gl in order[:4]:
            for bad, bl in reversed(order):
                gap = bl["loss"] - gl["loss"]
                if gap < .075:
                    break
                delta = tuple(g-b for g,b in zip(pack(good),pack(bad)))
                if any(delta):
                    comparisons.append((delta,gap))
                if len(comparisons) >= 24:
                    break
            if len(comparisons) >= 24:
                break
        total = max(1,len(comparisons))
        yield from ((delta,gap/total) for delta,gap in comparisons)


def dot(weights, row):
    return sum(a*b for a,b in zip(weights,row))


def fit(corpus, epochs=24, trust_radius=None):
    pairs = tuple(pairs_for(corpus))
    if not pairs:
        raise ValueError("no supervised feature differences found")
    original = list(pack(DEFAULT_WEIGHTS))
    weights = original.copy()
    history = []
    count = len(pairs)
    scale = sum(s for _,s in pairs)
    order = list(range(count))
    rng = Random(20261202)
    for epoch in range(epochs):
        rng.shuffle(order)
        for index in order:
            vector, importance = pairs[index]
            alignment = max(-50.,min(50.,dot(weights,vector)))
            gradient = importance/(1.+exp(alignment))
            for i,value in enumerate(vector):
                lower = 0. if trust_radius is None else max(0.,original[i]-trust_radius)
                upper = 12. if trust_radius is None else min(12.,original[i]+trust_radius)
                weights[i] = max(lower,min(upper,weights[i]+.15*(gradient*value - .035*(weights[i]-original[i])/count)))
        objective = sum(s*log1p(exp(max(-50.,min(50.,-dot(weights,v))))) for v,s in pairs)/scale
        history.append({"epoch":epoch+1,"pairwise_loss":objective})
    return dict(zip(NAMES,weights)),history,count


def performance(cases, weights, threshold, margin):
    totals = defaultdict(Counter)
    bins = defaultdict(Counter)
    strata = {}
    layers = defaultdict(Counter)
    for case in cases:
        part = case[2]
        tot = totals[part]
        tot["total"] += 1
        prediction = rank_in_case(case,weights)
        if prediction is None:
            tot["missing_candidate"] += 1
            continue
        group, value, difference, result = prediction
        tot["exact_top1"] += result["exact"]
        tot["oracle"] += any(losses["exact"] for _,losses in case[3])
        tot["loss_sum"] += result["loss"]
        layers[part + ":missing"].update(result["omissions"])
        layers[part + ":extra"].update(result["commissions"])
        if value >= threshold and difference >= margin and result["supports_full_shape"]:
            tot["accepted"] += 1
            tot["accepted_right"] += result["exact"]
        if part == "calibration":
            name = "gap<0.15" if difference < .15 else "gap<0.5" if difference < .5 else "gap>=0.5"
            name += "/score<1.5" if value < 1.5 else "/score>=1.5"
            bins[name].update(total=1,right=result["exact"])
            strata.setdefault(group, Counter()).update(total=1,right=result["exact"])
    return dict(totals),dict(bins),dict(layers),strata


def tune(corpus, weights):
    compare = []
    tune_rows = [row for row in corpus if row[2] == "tune"]
    for threshold in (-1.,-.2,.35,.75,1.0,1.5,2.0):
        for margin in (.001,.012,.025,.04,.10,.18,.25,.4):
            metrics = performance(tune_rows,weights,threshold,margin)[0]["tune"]
            coverage = metrics["accepted"]/max(1,metrics["total"])
            if coverage < .42:
                continue
            correct = metrics["accepted_right"]
            wrong = metrics["accepted"]-correct
            compare.append((correct - wrong * .75, correct, coverage, threshold, margin))
    if not compare:
        return MIN_SCORE, MIN_MARGIN, "manual_fallback_below_coverage_floor"
    *_, score_limit, margin = max(compare)
    return score_limit,margin,"fixed_tune_coverage_floor_0.42"


def load_training(sources):
    seen = set()
    seen_text = set()
    merged = []
    receipts = []
    for input_path, ref_path, answer_path in sources:
        prompts = {row["id"]:row for row in records(input_path)}
        refs = {row["id"]:row for row in records(ref_path)}
        added = 0
        duplicate = 0
        for recorded in records(answer_path):
            ident = recorded["id"]
            ref = refs[ident]
            marker = ref.get("split","dev")
            if marker not in {"dev","main_dev","development"}:
                raise ValueError(f"optimizer rejects non-development partitions: {marker}")
            gold = ref["reference"].get("graph")
            if gold is None or len(recorded["turns"]) != 1:
                continue
            source = prompts[ident]["turns"]
            form = "".join("".join(source).split()).rstrip("。！？?!")
            if ident in seen or form in seen_text:
                duplicate += 1
                continue
            seen.add(ident)
            seen_text.add(form)
            cluster = family(ref)
            options = []
            for item in recorded["turns"][0]["training"]:
                graph = item["graph"]
                verdict = loss(gold, graph)
                verdict["supports_full_shape"] = graph.get("kind") in {"event","operator"} and all(
                    not node.get("missing_roles") for _,node in walk(graph))
                options.append((item["features"],verdict))
            merged.append((ident,cluster,partition(cluster),tuple(options)))
            added += 1
        receipts.append({"input":digest(input_path),"reference":digest(ref_path),
                         "candidates":digest(answer_path),"joined_graph_targets":added,
                         "exact_normalized_duplicates_removed":duplicate})
    return merged,receipts


def cli():
    p=ArgumentParser(description=__doc__)
    p.add_argument("--bundle",nargs=3,action="append",type=Path,required=True,
                   metavar=("INPUT","REFERENCE","CANDIDATES"))
    p.add_argument("--weights",type=Path,required=True)
    p.add_argument("--report",type=Path,required=True)
    p.add_argument("--trust-radius",type=float,default=.24)
    args=p.parse_args()
    corpus,inputs=load_training(args.bundle)
    weights,history,count=fit(corpus,trust_radius=args.trust_radius)
    threshold,margin,tune_result=tune(corpus,weights)
    before,b0,before_layers,_=performance(corpus,DEFAULT_WEIGHTS,MIN_SCORE,MIN_MARGIN)
    after,b1,after_layers,cal_groups=performance(corpus,weights,threshold,margin)
    group_partitions=defaultdict(set)
    for _,g,part,_ in corpus:
        group_partitions[part].add(g)
    assert not any(a&b for key,a in group_partitions.items() for other,b in group_partitions.items() if key!=other)
    config={"weights":weights,"min_score":threshold,"min_margin":margin}
    result={"method":"nonnegative clipped pairwise logistic; path-aware loss; group-separated",
            "feature_order":NAMES,"seed":SEED,"supervised_pairs":count,"epochs":history,
            "trust_radius":args.trust_radius,
            "development_assets":inputs,"before":before,"after":after,"separate_layers_before":before_layers,
            "separate_layers_after":after_layers,"initial":DEFAULT_WEIGHTS,"fitted":config,
            "groups_by_split":{k:len(v) for k,v in group_partitions.items()},"tuning_rule":tune_result,
            "calibration":{"raw_group_bins":b1,"original_bins":b0,"groups":len(cal_groups),
                           "brier":None,"ece":None,"probability_export":False,
                           "scope":"group-held development raw score reliability; no probability model"}}
    for dst,val in ((args.report,result),(args.weights,config)):
        dst.write_text(dumps(val,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    print(dumps({"cases":len(corpus),"pairs":count,"tuning":tune_result,"before":before,"after":after},ensure_ascii=False))


if __name__=="__main__":
    cli()
