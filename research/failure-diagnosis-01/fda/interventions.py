"""Controlled, read-only diagnostic replay receipts; not online learning.

The caller runs the real engine in a fresh sandbox. Evidence is conditional on
measured case, frozen snapshot, intervention and comparator. A rescue is not
a proof that this is the sole root cause.
"""
from dataclasses import dataclass
from itertools import combinations
from math import factorial, isfinite
from .core import digest


@dataclass(frozen=True)
class Replay:
    case_id: str
    invariant_hash: str  # input, reference, runtime, weights, assets, route, config, comparator
    factors: tuple[str, ...]
    target_pass: bool | None
    loss: float | None
    outcome_hash: str  # stable functional result; exclude latency, PID, timestamps
    receipt_ref: str

    def __post_init__(self):
        if not self.case_id or not self.invariant_hash or not self.outcome_hash or not self.receipt_ref:
            raise ValueError('missing replay identity')
        if self.target_pass is not None and type(self.target_pass) is not bool:
            raise ValueError('target_pass must be bool/null')
        if tuple(sorted(set(self.factors))) != self.factors:
            raise ValueError('factor IDs must be unique and sorted')
        if self.loss is not None and (not isfinite(self.loss) or self.loss < 0):
            raise ValueError('invalid loss')


def assess(baseline, treatment, restored, *, sham=None):
    arms = [baseline, treatment, restored] + ([sham] if sham else [])
    if len({(r.case_id, r.invariant_hash) for r in arms}) != 1:
        raise ValueError('mismatched frozen context')
    if baseline.factors or restored.factors or not treatment.factors:
        raise ValueError('expected empty baseline/restore and nonempty intervention')
    if (baseline.outcome_hash, baseline.target_pass, baseline.loss) != (restored.outcome_hash, restored.target_pass, restored.loss):
        return {'status': 'RESTORE_MISMATCH', 'causal_claim': False}
    if sham and ((sham.outcome_hash, sham.target_pass, sham.loss) !=
                 (baseline.outcome_hash, baseline.target_pass, baseline.loss)):
        return {'status': 'SHAM_CHANGED_OUTCOME', 'causal_claim': False}
    if baseline.target_pass is None or treatment.target_pass is None:
        status = 'TARGET_UNSCORABLE'
    elif not baseline.target_pass and treatment.target_pass:
        status = 'TARGET_RESCUED'
    elif baseline.target_pass and not treatment.target_pass:
        status = 'TARGET_HARMED'
    else:
        status = 'NO_TARGET_CHANGE'
    gain = None if baseline.loss is None or treatment.loss is None else baseline.loss - treatment.loss
    return {'status': status, 'factors': list(treatment.factors), 'loss_reduction': gain,
            'causal_claim': False, 'evidence_grade': 'PAIRED_RESTORED_SHAM' if sham else 'PAIRED_RESTORED',
            'interpretation': 'observed effect of this intervention within frozen case; not unique root cause',
            'receipt_refs': [r.receipt_ref for r in arms]}


def coalition_values(replays, factors, *, value='loss'):
    """KVA export: fully measured small factorial design, no missing cells filled."""
    factors = tuple(sorted(set(factors)))
    if len(factors) > 8:
        raise ValueError('reference exact mode limited to 8 factors; use sampled KVA')
    rs = tuple(replays)
    if not rs or len({(r.case_id, r.invariant_hash) for r in rs}) != 1:
        raise ValueError('coalitions must share a frozen context')
    table = {}
    for r in rs:
        key = frozenset(r.factors)
        if key in table:
            raise ValueError('duplicate coalition; aggregate repeated trials explicitly')
        score = (-r.loss if r.loss is not None else None) if value == 'loss' else (None if r.target_pass is None else float(r.target_pass))
        if score is None:
            raise ValueError('unscored coalition')
        table[key] = score
    expected = {frozenset(c) for n in range(len(factors)+1) for c in combinations(factors, n)}
    if set(table) != expected:
        raise ValueError('incomplete/extra coalition cells')
    return table


def exact_shapley(table, factors):
    """Small cross-check only. Main project may reuse the established KVA engine."""
    factors = tuple(sorted(set(factors)))
    n = len(factors)
    out = {}
    for f in factors:
        others = [x for x in factors if x != f]
        out[f] = sum(factorial(k)*factorial(n-k-1)/factorial(n)*
                     (table[frozenset(s)|{f}]-table[frozenset(s)])
                     for k in range(n) for s in combinations(others,k))
    return out
