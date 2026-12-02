"""Offline diagnosis with separate observations and causal evidence."""
# Codex, 2026-12-02: preserve unknown and concurrent hypotheses in diagnosis v1.
from dataclasses import dataclass

from .core import Observation
from .taxonomy import EXTENSIONS, TAXONOMY


@dataclass(frozen=True)
class Hypothesis:
    code: str
    scope: str
    supports: tuple[str, ...] = ()
    counters: tuple[str, ...] = ()
    experiment: dict | None = None

    def __post_init__(self):
        if not self.code or not self.scope:
            raise ValueError('hypothesis needs a reason code and a scope')
        if not all(isinstance(ref, str) and ref for ref in (*self.supports, *self.counters)):
            raise ValueError('evidence references must be nonempty strings')


def evaluate(pipeline, observations, hypotheses=(), *, registered_reasons=()):
    """Build a scoped private diagnostic view without assigning untested causes."""
    observations = tuple(observations)
    if not all(isinstance(row, Observation) for row in observations):
        raise ValueError('expected Observation rows')
    frontier = pipeline.frontier(observations)
    known_reasons = TAXONOMY.keys() | EXTENSIONS.keys() | set(registered_reasons)

    verified = set()
    independent = set()
    evidence = []
    for hypothesis in hypotheses:
        if hypothesis.code not in known_reasons:
            raise ValueError(f'unregistered cause code: {hypothesis.code}')
        experiment = hypothesis.experiment or {}
        grade = experiment.get('evidence_grade')
        restored = (experiment.get('status') == 'TARGET_RESCUED'
                    and grade in {'PAIRED_RESTORED', 'PAIRED_RESTORED_SHAM'}
                    and len(experiment.get('receipt_refs', ())) >= 3)
        confirmed = restored and bool(hypothesis.supports) and not hypothesis.counters
        if confirmed:
            verified.add(hypothesis.code)
            if len(experiment.get('factors', ())) == 1:
                independent.add(hypothesis.code)
        evidence.append({
            'code': hypothesis.code, 'scope': hypothesis.scope,
            'supports': list(hypothesis.supports), 'counters': list(hypothesis.counters),
            'experiment': hypothesis.experiment,
            'evidence_grade': grade if confirmed else
                'CONFLICTING_EVIDENCE' if hypothesis.counters else
                'OBSERVATIONAL' if hypothesis.supports else 'PROPOSED',
        })
    # A successful intervention in an otherwise unscored case is insufficient
    # for attributing a declared pipeline failure.
    if not frontier:
        verified.clear()
    causes = sorted(verified)
    return {
        'schema_version': 'fda.diagnosis.v1', 'privacy': 'LOCAL_ONLY',
        'frontier': frontier,
        'observations': [
            {'stage': row.stage, 'state': row.state.value, 'code': row.code,
             'scope': row.scope, 'refs': list(row.refs)}
            for row in observations
        ],
        'hypotheses': evidence, 'supported_causes': causes,
        'primary_cause': causes[0] if len(causes) == len(frontier) == 1 and causes[0] in independent
            and not frontier[0]['unobserved_prerequisites'] else
            'MULTIPLE_SUPPORTED' if len(causes) > 1 else 'UNLOCALIZED',
    }
