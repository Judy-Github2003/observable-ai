"""Codex, 2026-12-02. Observe actual frozen SL01 boundaries without modifying them."""
from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
import json
from pathlib import Path
import sys

from fda.core import Recorder, digest

HISTORICAL_PACKAGES = ('semantic-conversion-02', 'semantic-solver-01',
                       'semantic-solver-02', 'semantic-learning-01')

NOTES = {
    'bound': ('binding', 'BIND'), 'role_type_conflict': ('constraints', 'REJECT'),
    'learning_weighted_binding': ('binding', 'BIND'), 'delayed_binding': ('binding', 'BIND'),
    'operator_proposal': ('scope', 'PROPOSE'), 'scope_rejected': ('scope', 'REJECT'),
    'shared_roles': ('composition', 'COMPOSE'), 'native_pivotal': ('composition', 'COMPOSE'),
    'local_controller_scope': ('scope', 'COMPOSE'), 'discourse_search': ('scope', 'COMPOSE'),
    'composed_scope': ('composition', 'COMPOSE'), 'graded_scope_join': ('composition', 'COMPOSE'),
    'sl01_scope_join': ('composition', 'COMPOSE'), 'sl01_discourse': ('scope','COMPOSE'),
    'weighted_binding': ('binding','BIND'),
}


def frozen_imports(research):
    """Resolve the four exact historical source directories before importing the engine."""
    research = Path(research).resolve()
    for directory in HISTORICAL_PACKAGES:
        path = research / directory
        if not path.is_dir():
            raise FileNotFoundError(path)
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))
    for package, branch in zip(('scvc02','solver01','solver02','sl01'), HISTORICAL_PACKAGES):
        loaded = sys.modules.get(package)
        if loaded is not None:
            origin = getattr(loaded, '__file__', None)
            origins = [origin] if origin else list(getattr(loaded, '__path__', ()))
            if not origins or not any(Path(origin).resolve().is_relative_to(research / branch) for origin in origins):
                raise ValueError('Historical runtime was already imported from another root')


class ObservationRun:
    """Private detail is keyed to the neutral recorder event IDs and bounded by its cap."""

    def __init__(self, recorder, mode):
        self.recorder = recorder
        self.mode = mode
        self.detail = {}
        self.turn = 0
        self.parse_index = 0
        self.calls = []

    @property
    def full(self):
        return self.mode == 'full'

    def event(self, stage, kind, code, detail=None, work=None, span=None, count=1):
        if not count:
            return
        ident = self.recorder.emit(stage, kind, code, count=count)
        if ident is not None and self.full:
            scope = {'turn': self.turn, 'parse': self.calls[-1] if self.calls else None}
            if work is not None:
                scope.update(route=work.route, lane=work.lane, span=span)
            self.detail[ident] = {**scope, 'data': detail}
        return ident

    def receipt(self):
        return {'protocol': 'fda.sl01.capture.v1', 'recorder': self.recorder.receipt(),
                'private_detail': self.detail}


@contextmanager
def observe(engine, context, mode='full', cap=2500, *, run_id='sl01', case_id='request'):
    if mode not in {'off','counters','full'}:
        raise ValueError('FDA mode must be off, counters or full')
    recorder = Recorder(run_id, case_id, context=context, mode=mode, cap=cap)
    observation = ObservationRun(recorder, mode)
    # No active request or analysis instrumentation when the mode is off.
    token = engine.fda_request.set(observation if mode != 'off' else None)
    try:
        yield observation
    finally:
        engine.fda_request.reset(token)


def _lexeme(item):
    value = getattr(item, 'value', None)
    return {'sense': item.key, 'surface': item.surface, 'type': item.semantic_type, 'pos': item.category,
            'evidence': item.evidence, 'source': getattr(value, 'namespace', None),
            'native_id': getattr(value, 'native_identity', None),
            'type_contracts': getattr(value, 'type_contracts', ())}


def _candidate(item):
    return {'graph': item.graph, 'construction': item.construction, 'evidence': item.evidence,
            'score': item.score, 'complete': item.complete, 'uncertain': item.uncertain}


class ObservedWork:
    """Overrides wrap the inherited calls once; no extra semantic lookup or search."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fda = self.engine.fda_request.get()

    def lookup_nominal(self, value):
        teacher, source = super().lookup_nominal(value)
        obs = self.fda
        if obs:
            obs.event('lexical', 'LOOKUP', 'HIT' if teacher or source else 'MISS',
                      {'surface': value, 'teacher': [_lexeme(row) for row in teacher],
                       'source': [_lexeme(row) for row in source]} if obs.full else None, self)
        return teacher, source

    def nominal(self, lo, hi):
        rows = super().nominal(lo, hi)
        obs = self.fda
        if obs:
            obs.event('lexical', 'RETAIN', 'NOMINAL_CANDIDATES',
                      [{'graph': row.graph, 'evidence': row.evidence} for row in rows] if obs.full else None,
                      self, (lo, hi), count=max(1, len(rows)))
            if len(rows) == 8:
                obs.recorder.mark_limit('lexical')
        return rows

    def frame_anchors(self, lo, hi):
        rows = super().frame_anchors(lo, hi)
        obs = self.fda
        if obs:
            obs.event('predicate', 'PROPOSE', 'ANCHOR_SCAN',
                      [{'span': [start, end], 'frame': frame.key, 'evidence': frame.evidence,
                        'roles': [(role.name, role.types) for role in frame.roles]}
                       for start, end, frame in rows] if obs.full else None,
                      self, (lo, hi), count=max(1, len(rows)))
        return rows

    def _solve_roles(self, frame, domains, construction, polarity, anchor):
        obs = self.fda
        if obs:
            obs.event('construction','PROPOSE','MATCHING_LAYOUT',
                      {'construction': construction, 'predicate': frame.key, 'polarity': polarity}
                      if obs.full else None, self, anchor)
            obs.event('argument','BIND','BEFORE_CONSTRAINT_FILTER',
                      {'construction': construction, 'predicate': frame.key,
                       'domains': {frame.roles[i].name if 0 <= i < len(frame.roles) else str(i):
                                   [{'span': row.span, 'graph': row.nominal.graph} for row in options]
                                   for i, options in domains.items()}} if obs.full else None,
                      self, anchor)
        rows = super()._solve_roles(frame, domains, construction, polarity, anchor)
        if obs:
            obs.event('binding', 'RETAIN', 'ROLE_ASSIGNMENTS',
                      {'construction': construction, 'predicate': frame.key,
                       'bindings': [{frame.roles[i].name: nominal.graph for i, nominal in row.items()}
                                    for row in rows]} if obs.full else None,
                      self, anchor, count=max(1, len(rows)))
        return rows

    def clause(self, lo, hi):
        obs = self.fda
        initial = len(self.pruning)
        rows = super().clause(lo, hi)
        if obs:
            # Recursive calls already emit their own pruning. The outer report
            # later contains the original exhaustive omission ledger.
            if len(self.pruning) != initial:
                obs.recorder.mark_limit('span')
            obs.event('span', 'RETAIN', 'SPAN_CANDIDATES',
                      [_candidate(row) for row in rows] if obs.full else None,
                      self, (lo, hi), count=max(1, len(rows)))
        return rows

    def _retention_key(self, entry):
        key = super()._retention_key(entry)
        obs = self.fda
        if obs:
            _, candidate = entry
            span = self.learn_spans[-1] if self.learn_spans else None
            obs.event('span_pool', 'SCORE', 'CANDIDATE_BEFORE_LOCAL_RETENTION',
                      {'candidate': _candidate(candidate), 'priority': key[0]}
                      if obs.full else None, self, span)
        return key

    def _limit(self, span, reason, discarded, **details):
        result = super()._limit(span, reason, discarded, **details)
        obs = self.fda
        if obs:
            obs.event('search', 'PRUNE', reason, {'reported': discarded, **details}
                      if obs.full else None, self, span, count=max(1, discarded))
            obs.recorder.mark_limit('search')
        return result

    def note(self, stage, **values):
        super().note(stage, **values)
        obs = self.fda
        if obs and stage in NOTES:
            phase, kind = NOTES[stage]
            obs.event(phase, kind, stage, values if obs.full else None, self,
                      values.get('span', values.get('anchor')))


@lru_cache(maxsize=1)
def _engine_type():
    from sl01.live import LearningEngine
    from solver02.memory import GradedSession
    from scvc02.engine import SPAN_TRANSLATION

    class SessionHooks:
        def _query_worlds(self, rows, surface):
            result = super()._query_worlds(rows, surface)
            obs = self.engine.fda_request.get()
            if obs:
                eligible = [row for row in rows if row['graph'].get('operator') == 'question']
                obs.event('query_parse', 'SELECT', 'MEMORY_QUESTION_ROWS', eligible if obs.full else None)
                obs.event('retrieval', 'RETRIEVE', result['status'],
                          result['hypotheses'] if obs.full else None)
                obs.event('execution', 'EXECUTE', 'BRANCH_PROJECTION',
                          {'hypotheses': result['hypotheses'], 'value': result['value']}
                          if obs.full else None)
                for stage in ('query_parse','retrieval','execution'):
                    obs.recorder.finish_stage(stage)
            return result

        def _update(self, rows, record, surface):
            result = super()._update(rows, record, surface)
            obs = self.engine.fda_request.get()
            if obs:
                attempts, dropped, changed = result
                obs.event('premise_update', 'ASSERT', 'STATE_CHANGED' if changed else 'UNCHANGED',
                          {'attempts': attempts, 'world_omissions': dropped} if obs.full else None)
                if dropped:
                    obs.recorder.mark_limit('premise_update')
                obs.recorder.finish_stage('premise_update')
            return result

        def turn(self, text, trace=False):
            obs = self.engine.fda_request.get()
            if obs:
                obs.turn += 1
            return super().turn(text, trace)

        def _turn(self, record, trace):
            obs = self.engine.fda_request.get()
            if not obs:
                return super()._turn(record, trace)
            from dataclasses import asdict
            before = digest([asdict(world) for world in self.worlds]) if obs.full else None
            result = super()._turn(record, trace)
            obs.event('state', 'VERIFY', 'PRIVATE_SESSION_SNAPSHOT',
                      {'before_sha256': before, 'after_sha256': digest([asdict(w) for w in self.worlds]),
                       'state': result['state']} if obs.full else None)
            obs.event('realization', 'REALIZE', result['state']['answer_status'],
                      {'answer': result['answer']} if obs.full else None)
            for stage in ('state','realization'):
                obs.recorder.finish_stage(stage)
            return result

    class ObservedLearningEngine(LearningEngine):
        def __init__(self, *args, **kwargs):
            self.fda_request = ContextVar('fda_request', default=None)
            super().__init__(*args, **kwargs)
            self.fda_work_type = type('ObservedChart', (ObservedWork, self.analysis_type), {})
            self.recovery_type = type('ObservedRecovery', (ObservedWork, self.recovery_type), {})
            # R05 installs a bound ContractSession factory on the instance.
            # Keep that exact class and select observers around its methods.
            factory = self.__dict__.pop('session', None)
            self.fda_session_factory = factory
            base = factory.func if factory else GradedSession
            self.fda_session_type = type('ObservedSession', (SessionHooks, base), {})

        @property
        def domain_observer(self):
            # On the frozen W0 path observer presence itself can select a
            # different binding algorithm. Never enable the observer there.
            obs = self.fda_request.get()
            return self._observe_domain if self.learned and self.learn_role and obs and obs.full else None

        @domain_observer.setter
        def domain_observer(self, observer):
            if observer is not None:
                raise ValueError('FDA controls the diagnostic role observer')

        def _observe_domain(self, layout):
            obs = self.fda_request.get()
            if obs:
                obs.event('constraints','BIND','AFTER_CONSTRAINT_FILTER',layout if obs.full else None)
                if layout['search_limited']:
                    obs.recorder.mark_limit('binding')

        def _work(self, args, forest):
            if self.fda_request.get() is None:
                return super()._work(args, forest)
            return self.fda_work_type(*args, forest=forest)

        def _retain_roots(self, rows, forest, works, surface):
            obs = self.fda_request.get()
            if obs and rows:
                for row in rows:
                    obs.event('root_pre_forest','PROPOSE','RANKED_INPUT_TO_FOREST',row if obs.full else None)
            retained = super()._retain_roots(rows, forest, works, surface)
            if obs:
                for work in works:
                    report = work.report()
                    if work.diagnostic:
                        for row in work.root_generations:
                            obs.event('root_before_beam', 'PROPOSE', 'INHERITED_PREBEAM_ROOT',
                                      row if obs.full else None, work, (0, len(surface)))
                        obs.recorder.finish_stage('root_before_beam')
                    obs.event('work','VERIFY','REAL_SEARCH_WORK',
                              {k: v for k, v in report.items() if k not in {'trace','root_before_beam'}}
                              if obs.full else None, work, (0, len(surface)))
                    for item in report.get('pruning', ()):
                        obs.event('span','PRUNE',item['reason'], item if obs.full else None,
                                  work, item['span'], item.get('discarded') or 1)
                    if work.exhausted:
                        obs.recorder.mark_limit('search')
                for row in retained:
                    obs.event('root_pre_validation','RETAIN','FOREST_ROOT',row if obs.full else None)
                for stage in ('root_pre_forest','root_pre_validation','work','search'):
                    obs.recorder.finish_stage(stage)
            return retained

        def _validate(self, row, surface, observations):
            result = super()._validate(row, surface, observations)
            obs = self.fda_request.get()
            if obs:
                obs.event('validation','VERIFY','VALID' if result.valid else 'REJECTED',
                          {'graph': row['graph'], 'result': result.as_dict()} if obs.full else None)
            return result

        def session(self, route='joint', budget=2048):
            if self.fda_request.get() is None or 'graded-memory' in self.disabled:
                if self.fda_session_factory:
                    return self.fda_session_factory(route, budget)
                return super().session(route, budget)
            return self.fda_session_type(self, route, budget)

        def parse(self, text, *args, **kwargs):
            obs = self.fda_request.get()
            if not obs:
                return super().parse(text, *args, **kwargs)
            obs.parse_index += 1
            obs.calls.append(obs.parse_index)
            try:
                offsets = [index for index, char in enumerate(text) if not char.isspace()] if obs.full else None
                obs.event('input','LOOKUP','ORIGINAL_TO_COMPACT',
                          {'raw_offsets': offsets,
                           'compact': ''.join(text[i] for i in offsets).translate(SPAN_TRANSLATION)}
                          if obs.full else None)
                result = super().parse(text, *args, **kwargs)
                for row in result.get('interpretations', ()):
                    obs.event('scoring','SCORE','INTERPRETATION',
                              {key: row.get(key) for key in ('graph','candidate_id','score','sl01_features',
                               'sl01_offset','sl01_delta','hard_rejected','issues','derivations')}
                              if obs.full else None)
                obs.event('selection','SELECT',result['status'],
                          {'decision': result.get('decision'), 'graph': result.get('graph'),
                           'display_count': len(result['candidates']),
                           'search_used': result['trace'].get('used')} if obs.full else None)
                for stage in ('input','selection','scoring','validation'):
                    obs.recorder.finish_stage(stage)
                return result
            finally:
                obs.calls.pop()

    return ObservedLearningEngine


def load_engine(research, *, checkpoint, source=None, overlay=None, context_overlay=None,
                knowledge=True, disabled=(), instrumented=True):
    frozen_imports(research)
    from sl01.live import LearningEngine
    from sl01.params import SparseAdaGrad
    weights = SparseAdaGrad.restore(json.loads(Path(checkpoint).read_bytes())).weights if checkpoint else {}
    implementation = _engine_type() if instrumented else LearningEngine
    return implementation(learned=weights, source_path=source, overlay=overlay,
                          context_overlay=context_overlay, knowledge=knowledge, disabled=disabled)
