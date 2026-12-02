"""Reusable domain profiles. Prerequisite DAGs are per task, not a global mandatory sequence."""
from .core import Pipeline, Stage


def semantic():
    return Pipeline([Stage('lexical'),Stage('sense',('lexical',)),Stage('predicate',('lexical',)),
        Stage('type_mapping',('sense',)),Stage('frame',('predicate',)),
        Stage('argument',('lexical',)),Stage('binding',('argument','frame','type_mapping')),
        Stage('construction',('lexical',)),Stage('composition',('binding','construction')),
        Stage('scope',('composition',)),Stage('root',('scope',)),Stage('retention',('root',)),
        Stage('ranking',('retention',)),Stage('acceptance',('ranking',))])


def dialogue():
    return Pipeline([Stage('premise_parse'),Stage('premise_update',('premise_parse',)),
        Stage('query_parse'),Stage('retrieve',('premise_update','query_parse')),
        Stage('derive',('retrieve',)),Stage('realize',('derive',))])


def reasoning():
    return Pipeline([Stage('goal'),Stage('premises'),Stage('rule_search',('goal','premises')),
        Stage('proof',('rule_search',)),Stage('answer',('proof',))])


def action():
    return Pipeline([Stage('goal'),Stage('plan',('goal',)),Stage('authorization',('goal',)),
        Stage('preconditions',('plan',)),Stage('dry_run',('plan','authorization','preconditions')),
        Stage('verification',('dry_run',))])
