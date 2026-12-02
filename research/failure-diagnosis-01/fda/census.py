"""Aggregate by cohort, metric, unit, split and runtime arm."""
# Codex, 2026-12-02: aggregate streaming input and preserve unscored denominators.
from collections import Counter
from dataclasses import dataclass, field


GROUP_KEYS = ('cohort', 'arm', 'metric', 'unit', 'split')
LEGACY_PASS_STAGES = {'CORRECT_ACCEPTED', 'ANSWER_CORRECT', 'CONTROL_PASS', 'SUCCESS'}


@dataclass
class _Group:
    stages: Counter = field(default_factory=Counter)
    causes: Counter = field(default_factory=Counter)
    supported: Counter = field(default_factory=Counter)
    visibility: Counter = field(default_factory=Counter)
    eligible: int = 0
    acceptance_N: int = 0
    accepted_correct: int = 0
    accepted_wrong: int = 0

    def add(self, row):
        stage = row['stage']
        self.stages[stage] += 1
        target = row.get('target_pass', None if stage == 'UNSCORABLE' else stage in LEGACY_PASS_STAGES)
        if target is not None and type(target) is not bool:
            raise ValueError('target_pass must be bool/null')
        self.eligible += target is not None
        if target is False:
            self.causes[row.get('primary_cause') or 'UNLOCALIZED'] += 1
            self.supported.update(set(row.get('supported_causes', ())))
        self.visibility.update(set(row.get('visibility_flags', ())))
        accepted_correct = row.get('accepted_correct')
        accepted_wrong = row.get('accepted_wrong')
        if type(accepted_correct) is bool and type(accepted_wrong) is bool:
            if accepted_correct and accepted_wrong:
                raise ValueError('acceptance cannot be both correct and wrong')
            self.acceptance_N += 1
            self.accepted_correct += accepted_correct
            self.accepted_wrong += accepted_wrong

    def aggregate(self, keys):
        n = sum(self.stages.values())
        accepted = self.accepted_correct + self.accepted_wrong
        return {**dict(zip(GROUP_KEYS, keys)), 'N': n, 'eligible': self.eligible,
                'stage_counts': dict(self.stages), 'stage_denominator': n,
                'failure_denominator': sum(self.causes.values()),
                'primary_cause_counts': dict(self.causes),
                'nonexclusive_supported_cause_counts': dict(self.supported),
                'visibility_flags': dict(self.visibility), 'acceptance_scored_N': self.acceptance_N,
                'accepted_correct': self.accepted_correct, 'accepted_wrong': self.accepted_wrong,
                'accepted_precision': self.accepted_correct / accepted if accepted else None}


def summarize(rows):
    seen = set()
    cohorts = {}
    for r in rows:
        group = tuple(r[k] for k in GROUP_KEYS)
        if not all(isinstance(key, str) and key for key in group):
            raise ValueError('invalid census group identity')
        case_id, turn = r['case_id'], r['turn']
        if not isinstance(case_id, str) or not case_id or type(turn) is not int or turn < 0:
            raise ValueError('invalid census case or turn identity')
        key = group + (case_id, turn)
        if key in seen:
            raise ValueError('duplicate analysis unit')
        seen.add(key)
        if group not in cohorts:
            cohorts[group] = _Group()
        cohorts[group].add(r)
    return {'schema_version': 'fda.census.v1',
            'groups': [cohorts[group].aggregate(group) for group in sorted(cohorts)],
            'warning': 'Cohorts may overlap. Do not sum them or treat stage labels as causes. Multi-cause counts are nonexclusive.'}
