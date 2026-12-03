# Codex 2026-12-03. Recount primary blind evaluation dispositions independently.
"""Check prediction pairing, admission, POS and segmentation without student imports."""
from argparse import ArgumentParser
from collections import Counter
import gzip
import hashlib
import json
import math
from pathlib import Path
import random


def read_rows(path):
    reader = gzip.open if path.suffix == ".gz" else Path.open
    with reader(path, "rt", encoding="utf8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def index(rows):
    items = {row["id"]: row for row in rows}
    if len(items) != len(rows):
        raise ValueError("Duplicate case ID")
    return items


def prediction(row):
    if "admission" in row:
        return row
    for key in ("prediction", "result", "output", "response"):
        child = row.get(key)
        if isinstance(child, dict) and "admission" in child:
            return child
    raise ValueError(f"{row['id']} does not have a semantic result with admission")


def estimate(hits, total):
    if not total:
        return {"correct": hits, "total": total, "value": None, "wilson95": None}
    p = hits / total
    z = 1.95996398454
    w = 1 + z**2/total
    center = (p + z**2/(2*total))/w
    half = z*math.sqrt(p*(1-p)/total + z**2/(4*total**2))/w
    return {"correct":hits,"total":total,"value":p,
            "wilson95":[max(0,center-half),min(1,center+half)]}


def bootstrap(groups, seed=20261203):
    # Separate authored and structured strata during scene-group resampling.
    if not groups:
        return None
    sample = random.Random(seed)
    strata = [tuple(values) for values in groups.values()]
    rates = []
    for _ in range(2000):
        chosen = [sample.choice(stratum) for stratum in strata for _ in stratum]
        total = sum(row[1] for row in chosen)
        if total:
            rates.append(sum(row[0] for row in chosen) / total)
    rates.sort()
    return [rates[int(len(rates)*.025)], rates[int(len(rates)*.975)]] if rates else None


def boundary_set(words):
    p = 0
    edges = set()
    for word in words:
        p += len(word)
        edges.add(p)
    edges.discard(p)
    return edges


def normalized_scope(value):
    tag = value.upper()
    return {"NEGATED":"NEGATION", "VOLITION":"WISH", "QUOTE":"QUOTED",
            "REPORTED":"EPISTEMIC_REPORT"}.get(tag,tag)


def recount(inputs, refs, answers):
    if inputs.keys() != refs.keys() or inputs.keys() != answers.keys():
        raise ValueError(f"Case pairing incomplete. Input={len(inputs)} Reference={len(refs)} Prediction={len(answers)}")
    admission = Counter()
    syntax = Counter()
    by_stratum = Counter()
    groups = {}
    unknown_labels = Counter()
    scope_coverage = Counter()
    scope_diagnostics = []
    pos_hits = pos_n = 0
    guessed_edges = true_edges = shared_edges = exact = 0
    for key, inp in inputs.items():
        gold = refs[key]
        result = prediction(answers[key])
        if "raw_text" in result and result["raw_text"] != inp["text"]:
            raise ValueError(f"{key} raw text changed")
        expected = gold["expected"]
        actual = result["admission"]
        labelled = expected["status"]
        accepted = actual.get("status", actual.get("admission", "MISSING"))
        admission[labelled,accepted] += 1
        expected_scopes = {normalized_scope(v) for v in expected.get("scopes") or ()}
        if expected_scopes:
            for item in sorted(expected_scopes):
                scope_coverage[item,accepted] += 1
        if accepted == "ACCEPT" and expected_scopes:
            actual_scopes = {normalized_scope(row["kind"]) for row in result.get("scopes",()) if row.get("kind")}
            absent = expected_scopes - actual_scopes
            cores = result.get("cores",())
            has_verified_fact = any(c.get("verified_fact") for c in cores)
            whole_nonasserted = bool(expected_scopes & {"NEGATION","WISH","QUESTION","CONDITIONAL"})
            sole_scope_can_assert_outer = bool(expected_scopes & {"QUOTED","EPISTEMIC_REPORT"})
            naked_assertion = whole_nonasserted and not sole_scope_can_assert_outer and any(
                c.get("commitment") == "textual_assertion" for c in cores)
            if absent or has_verified_fact or naked_assertion:
                scope_diagnostics.append({"id":key,"missing":sorted(absent),
                                          "verified_fact":has_verified_fact,
                                          "unscoped_assertion":naked_assertion})
        syntax[expected["syntax_status"],actual.get("syntax_status","MISSING")] += 1
        by_stratum[gold["stratum"],labelled,accepted] += 1
        if labelled in {"ACCEPT","REJECT"}:
            cell = groups.setdefault((gold["stratum"],gold["case_group"],labelled),[0,0])
            cell[0] += accepted == labelled
            cell[1] += 1
        try:
            tokens = result["tokens"]
            predicted_words = [row["surface"] for row in tokens]
        except (KeyError, TypeError):
            predicted_words = []
            tokens = []
        reference_words = inp["tokens"]
        predicted_by_span = {}
        cumulative = 0
        for item in tokens:
            word = item["surface"]
            start, end = item.get("span") or (cumulative,cumulative+len(word))
            cumulative = end
            predicted_by_span[(start,end)] = item.get("pos_selected")
        cumulative = 0
        for word, tag in zip(reference_words,gold["pos"],strict=True):
            end = cumulative+len(word)
            if tag and tag != "PUNCT":
                pos_n += 1
                pos_hits += predicted_by_span.get((cumulative,end)) == tag
            cumulative = end
        if not predicted_words and accepted == "ACCEPT":
            unknown_labels["ACCEPT_WITHOUT_OUTPUT_TOKENS"] += 1
        if "".join(predicted_words) == inp["text"]:
            got = boundary_set(predicted_words)
        else:
            # Missing output tokens count as no B boundaries; an absent parse
            # may still return a full segmentation, which is scored normally.
            got = set()
        want = boundary_set(reference_words)
        guessed_edges += len(got)
        true_edges += len(want)
        shared_edges += len(got & want)
        exact += bool(predicted_words) and predicted_words == reference_words
    metrics = {}
    for label in ("ACCEPT","REJECT"):
        hit, n = admission[label,label],sum(v for (wanted,_),v in admission.items() if wanted==label)
        grouped = {}
        for (stratum,_,wanted), counts in groups.items():
            if label == wanted:
                grouped.setdefault(stratum,[]).append(counts)
        measured = estimate(hit,n)
        measured["stratified_scenario_bootstrap95"] = bootstrap(grouped)
        metrics[label] = measured
    metrics["point_POS_all_annotated_nonpunctuation"] = estimate(pos_hits,pos_n)
    metrics["token_boundary"] = {
        "actual":guessed_edges,"reference":true_edges,"intersection":shared_edges,
        "f1":(2*shared_edges/(guessed_edges+true_edges) if guessed_edges+true_edges else None),
        "exact":estimate(exact,len(refs))}
    return {"n_rows":len(refs), "metrics":metrics,
            "admission_confusion":[[x,y,n] for (x,y),n in sorted(admission.items())],
            "syntax_status_confusion":[[x,y,n] for (x,y),n in sorted(syntax.items())],
            "stratum_admission_confusion":[[s,x,y,n] for (s,x,y),n in sorted(by_stratum.items())],
            "scope_coverage_by_operator_and_admission":[[s,a,n] for (s,a),n in sorted(scope_coverage.items())],
            "scope_diagnostics":scope_diagnostics,
            "prediction_contract_warnings":dict(unknown_labels)}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--references", type=Path, required=True)
    parser.add_argument("--prediction", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    paths = (args.inputs,args.references,args.prediction)
    result = recount(*(index(read_rows(path)) for path in paths))
    result["sha256"] = {path.name:hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}
    args.out.write_text(json.dumps(result,ensure_ascii=False,indent=2) + "\n",encoding="utf8")


if __name__ == "__main__":
    main()
