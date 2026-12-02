"""Evaluator-only local role-domain checks for aligned, scoped references.

Never infer token spans from an entity name. Accept already reviewed internal
frame/role IDs; source-native role labels need an explicit mapping first.
"""
from .core import presence, State


def role_domain(layouts, *, frame_id, role_id, expected_name=None, anchor=None,
                expected_span=None, expected_sense=None, visibility='BOUNDED',
                offset_profile=None, actual_offset_profile=None):
    if expected_name is None and expected_sense is None and expected_span is None:
        raise ValueError('no role reference')
    if expected_span is not None or anchor is not None:
        if not offset_profile or offset_profile != actual_offset_profile:
            return {'state': State.UNKNOWN.value, 'reason':'OFFSET_PROFILE_UNVERIFIED'}
    if layouts is None:
        return {'state':State.UNKNOWN.value,'reason':'LAYOUTS_NOT_CAPTURED'}
    aligned=[x for x in layouts if x.get('predicate')==frame_id and
             (anchor is None or tuple(x.get('anchor') or ())==tuple(anchor))]
    if anchor is None and len({tuple(x.get('anchor') or ()) for x in aligned})>1:
        return {'state':State.UNKNOWN.value,'reason':'MULTIPLE_PREDICATE_OCCURRENCES'}
    if not aligned:
        # Lack of a captured layout cannot identify a missing dictionary entry.
        return {'state':State.UNKNOWN.value,'reason':'NO_ALIGNED_LAYOUT_OBSERVED'}
    domains=[x['domains'][role_id] for x in aligned if role_id in x.get('domains',{})]
    if not domains:
        return {'state':State.UNKNOWN.value,'reason':'ROLE_DOMAIN_NOT_CAPTURED'}
    choices=[c for opts in domains for c in opts]
    def matches(c):
        graph=c.get('graph') or {}
        return ((expected_name is None or graph.get('name')==expected_name) and
                (expected_sense is None or graph.get('sense')==expected_sense) and
                (expected_span is None or tuple(c.get('span') or ())==tuple(expected_span)))
    state,reason=presence(choices,matches,visibility=visibility)
    hit_ids={c['id'] for c in choices if matches(c) and 'id' in c}
    bindings=[a.get(role_id) for x in aligned for a in x.get('selected_assignments',())]
    return {'state':state.value,'reason':reason,'reference_kind':'NATIVE_OR_REVIEWED_SPAN' if expected_span is not None else 'VALUE_PROJECTION',
            'aligned_layout_count':len(aligned),'domain_choice_count':len(choices),
            'matching_choice_count':sum(matches(c) for c in choices),
            'selected_matching_observed': bool(hit_ids.intersection(bindings)),
            'scope': 'captured layout domains; no claim of exhaustive frame generation'}
