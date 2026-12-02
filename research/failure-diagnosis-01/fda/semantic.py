"""Evaluator-only bridge for existing graph capture formats.

Use the pinned legacy comparator; no gold is sent to the student. Root stage is
an observation, not a root cause. The caller must identify valid references.
"""
from .core import digest


def root_diagnosis(view, refs, matches, *, record_ref, mode='strict'):
    if not refs:
        return {'stage': 'UNSCORABLE', 'scope': mode, 'accepted_wrong': None,
                'root_cause': 'UNLOCALIZED', 'evidence': [record_ref]}
    def good(g):
        return isinstance(g, dict) and any(matches(ref, g) for ref in refs)
    generated = view.get('generated')
    retained = view.get('retained')
    top = view.get('top1', view.get('forced_graph'))
    accepted = view.get('accepted')
    final = view.get('graph', view.get('accepted_graph'))
    if type(accepted) is not bool:
        raise ValueError('accepted flag must be an observed boolean')
    if generated is not None and not isinstance(generated, list):
        raise ValueError('generated must be list or null')
    if retained is not None and not isinstance(retained, list):
        raise ValueError('retained must be list or null')
    root_hit = None if generated is None else any(good(g) for g in generated)
    keep_hit = None if retained is None else any(good(g) for g in retained)
    first_hit = good(top)
    final_hit = accepted and good(final)
    wrong = accepted and not good(final)
    flags = []
    if view.get('search_limited') or view.get('scope_budget_limited'):
        flags.append('SEARCH_LIMIT_REPORTED')
    if view.get('generated_scan_capped'):
        flags.append('CAP_REPORTED')
    if root_hit is not True and keep_hit is True:
        flags.append('ROOT_VISIBILITY_INCOMPLETE_OR_INCONSISTENT')
    if first_hit and keep_hit is not True:
        flags.append('TOP_RETENTION_VISIBILITY_INCOMPLETE_OR_INCONSISTENT')
    if final_hit:
        stage = 'CORRECT_ACCEPTED'
    elif first_hit:
        stage = 'FIRST_CORRECT_NOT_ACCEPTED' if not accepted else 'ACCEPTED_GRAPH_DIFFERS'
    elif keep_hit:
        stage = 'RANKING_MISS'
    elif root_hit and retained is not None:
        stage = 'RETENTION_MISS_OBSERVED'
    elif generated is None:
        stage = 'ROOT_NOT_OBSERVED'
    elif not generated:
        stage = 'EMPTY_OBSERVED_ROOT_POOL'
    elif not root_hit:
        stage = 'WRONG_ONLY_OBSERVED_ROOT_POOL'
    else:
        stage = 'UNSCORABLE'
    return {'stage': stage, 'scope': mode, 'root_observed': generated is not None,
            'any_root_observed': None if generated is None else bool(generated),
            'correct_root_observed': root_hit, 'correct_retained': keep_hit,
            'forced_first_correct': first_hit, 'accepted_correct': final_hit,
            'accepted_wrong': wrong, 'accepted': accepted,
            'root_cause': 'UNLOCALIZED', 'visibility_flags': flags,
            'root_absence_proves_impossibility': False,
            'evidence': [record_ref]}


def question_observation(view, history):
    """Mirror the observable memory/query fields in SL01's replay_sl01.result_view.

    Missing instrumentation is unknown; no answer label needed at runtime.
    Applied assertions are not necessarily the correct premises.
    """
    memory = view.get('trace', {}).get('memory') or {}
    question = memory.get('question')
    if not isinstance(question, dict):
        question = None
    retained = view.get('retained')
    has_question = None if retained is None else any(g.get('operator') == 'question'
                      for g in retained if isinstance(g, dict))
    applied = []
    visible = True
    for turn in history:
        attempts = (turn.get('trace', {}).get('memory') or {}).get('assertion_attempts')
        if attempts is None:
            visible = False
            continue
        applied += [s for a in attempts for s in a.get('asserted_paths', ()) if s.get('outcome') == 'APPLIED']
    return {'has_question_candidate': has_question,
            'any_prior_assertion_applied': True if applied else False if visible else None,
            'query_hypotheses_observed': None if question is None or 'hypotheses' not in question else bool(question['hypotheses']),
            'query_status': None if question is None else question.get('status'),
            'premises_are_correct': None,
            'root_cause': 'UNLOCALIZED'}


def feature_collision(rows, good, *, feature_key='features', offset_key='offset'):
    """Compare actual scored features AND fixed offsets, not just factor names."""
    if not rows or good(rows[0].get('graph')):
        return {'eligible': False, 'collision': None}
    first = rows[0]
    rivals = [r for r in rows[1:] if good(r.get('graph'))]
    if not rivals:
        return {'eligible': False, 'collision': None}
    fields = (feature_key, offset_key)
    if any(k not in r for r in [first, *rivals] for k in fields):
        return {'eligible': True, 'collision': None}
    tied = [r for r in rivals if all(r[k] == first[k] for k in fields)]
    return {'eligible': True, 'collision': bool(tied), 'tied_pairs': len(tied),
            'all_correct_tied': len(tied) == len(rivals),
            'scope': 'recorded feature vector and fixed offset only'}
