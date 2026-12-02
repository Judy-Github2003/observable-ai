"""Codex, 2026-12-02. Sparse gradient lineage and bounded role-domain diagnostics."""
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations
import json
from math import fsum, isfinite, sqrt


EPSILON = 1e-12


def content_id(obj):
    payload = json.dumps(obj, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return sha256(payload.encode("utf-8")).hexdigest()


def vector_norm(vector):
    return sqrt(fsum(value * value for value in vector.values()))


def role_gradient(gradient):
    result = {key: value for key, value in gradient.items() if key.startswith('["stage","role",')
              and value != 0.0}
    if any(not isfinite(value) for value in result.values()):
        raise ValueError("nonfinite role gradient")
    return result


def conflict_panel(vectors):
    """Separate directional opposition, cancellation and disjoint parameter support."""
    norms = {key: vector_norm(vector) for key, vector in vectors.items()}
    active = {key: vector for key, vector in vectors.items() if norms[key] > EPSILON}
    degree = Counter()
    pairs = []
    for (left_id, left), (right_id, right) in combinations(active.items(), 2):
        common = sorted(left.keys() & right.keys())
        dot = fsum(left[key] * right[key] for key in common)
        cosine = dot / (norms[left_id] * norms[right_id])
        negative = dot < -EPSILON
        if negative:
            degree.update([left_id, right_id])
        pairs.append({"left": left_id, "right": right_id, "shared_keys": len(common),
                      "negative": negative, "dot": dot, "cosine": cosine})
    buckets = defaultdict(list)
    for vector in active.values():
        for key, value in vector.items():
            buckets[key].append(value)
    exact_sum = {key: fsum(vals) for key, vals in buckets.items()}
    summed_abs = fsum(abs(value) for vals in buckets.values() for value in vals)
    surviving_abs = fsum(abs(value) for value in exact_sum.values())
    return {
        "norms": norms, "pairs": pairs, "negative_degree": dict(degree), "raw_sums": exact_sum,
        "nonzero_vectors": len(active), "pair_count": len(pairs),
        "overlapping_pairs": sum(row["shared_keys"] > 0 for row in pairs),
        "negative_dot_pairs": sum(row["negative"] for row in pairs),
        "sum_individual_l2": fsum(norms.values()), "sum_vector_l2": vector_norm(exact_sum),
        "opposing_keys": sum(min(vals) < 0 < max(vals) for vals in buckets.values()),
        "fully_cancelled_keys": sum(abs(exact_sum[k]) <= EPSILON and min(vals) < 0 < max(vals)
                                   for k, vals in buckets.items()),
        "l1_cancellation_fraction": 1 - surviving_abs / summed_abs if summed_abs else None,
    }


def observe_step(optimizer, values, sample_ids, normalizer):
    """Replay the frozen optimizer and verify its clipping and sparse regularization per key."""
    if normalizer < 1 or set(values) != set(sample_ids):
        raise ValueError("optimizer step requires exactly the declared sample contributions")
    buckets = defaultdict(list)
    for identifier in sample_ids:
        for key, value in values[identifier].items():
            buckets[key].append(value)
    gradient = {key: fsum(items) / normalizer for key, items in buckets.items()}
    before = optimizer.snapshot()
    touched = optimizer.update(gradient)
    after = optimizer.snapshot()
    ledger = {}
    for key, prior, value in touched:
        center = before["prior"].get(key, 0.0)
        regularization = before["l2"] * (prior - center)
        accumulated = after["squared"][key]
        raw = prior - before["lr"] * (gradient[key] + regularization) / sqrt(accumulated + 1e-8)
        clipped = min(center + before["bound"], max(center - before["bound"], raw))
        if clipped != value:
            raise ValueError("counter-recomputed AdaGrad step differs from actual update")
        ledger[key] = {
            "input_gradient": gradient[key], "sparse_regularization": regularization,
            "optimizer_accumulator_before": before["squared"].get(key, 0.0),
            "optimizer_accumulator_after": accumulated, "unclipped_weight": raw,
            "parameter_before": prior, "parameter_after": value, "clipped": raw != value,
            "changed": prior != value,
        }
    return {"sample_ids": sample_ids, "normalizer": normalizer, "aggregate_gradient": gradient,
            "before": before, "after": after, "per_key": ledger,
            "status": "PARAMETER_CHANGED" if any(item["changed"] for item in ledger.values())
                      else "UPDATE_NO_PARAMETER_CHANGE"}


def spans_overlap(left, right):
    return bool(left is not None and right is not None and left[0] < right[1] and right[0] < left[1])


def exact_source_theme_conflicts(domains, matching_themes):
    """Proof only over the explicitly captured source/theme options."""
    sources, themes = domains.get("source", ()), domains.get("theme", ())
    expected = [row for row in themes if row["id"] in matching_themes]
    pairs = [{"source": source["id"], "theme": theme["id"],
              "source_span": source["span"], "theme_span": theme["span"],
              "intersects": spans_overlap(source["span"], theme["span"])}
             for source in sources for theme in expected]
    return {"pairs": pairs, "source_count": len(sources), "exact_theme_count": len(expected),
            "every_pair_overlaps": bool(pairs) and all(row["intersects"] for row in pairs)}
