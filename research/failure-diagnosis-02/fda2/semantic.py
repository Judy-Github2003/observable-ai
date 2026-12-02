"""Codex, 2026-12-02. Observe frozen semantic call boundaries in one process."""
from collections import Counter
from contextlib import contextmanager
from dataclasses import fields, is_dataclass
import dis
from functools import lru_cache
from hashlib import file_digest
import math
from pathlib import Path
import sys
from types import FunctionType

from .core import Trace, digest


# Qualifiers are checked with the originating module. This list describes
# actual call sites. It is not an ordering or a list of inferred dependencies.
POINTS = {
    'scvc02.engine': {
        'parse', 'parse_document', 'lookup_nominal', 'nominal', 'frame_anchors',
        'role_ok', 'finish', 'daughters', 'entity_cover', 'compose_pair', 'complements',
    },
    'scvc02.sources': {
        '_fetch_lexemes', '_lexemes_cached', 'lexemes_many', 'lexemes', 'contracts',
        'support', 'contextual_senses',
    },
    'scvc02.source_lexical': {'cow_projection'},
    'scvc02.scope': {'operators_for', 'apply_scope'},
    'scvc02.teacher': {'accepts'},
    'solver01.constraints': {'solve', 'delayed_bindings', 'check'},
    'solver01.forest': {'add', 'note_omission', 'ranked', 'get_graph'},
    'solver01.validator': {'validate', 'issue', 'prove', 'source_attachment'},
    'solver02.engine': {'parse', '_retain_roots', '_validate', '_interpret'},
    'solver02.scoring': {'choose', 'evaluate', 'score_candidate', 'score'},
    'solver02.construction': {'_solve_roles', 'finish', 'clause', '_limit'},
    'solver02.memory': {
        '_surface', '_parts', '_time', '_context', '_candidates', '_update',
        '_query_worlds', '_turn', 'turn', '_change_activation', 'retract', 'restore',
        'bind', 'resolve', '_resolve', '_project', '_locate', '_advance',
    },
    'sl01.live': {'_solve_roles', '_learn_features', '_learn_score', '_retention_key', '_interpret'},
    'sl01.contracts': {'_update', '_query_worlds', '_turn'},
    'sl02.events': {'_sl02_events', '_sl02_domain', '_emit_layout', 'finish', 'event_weights'},
    'sl02.nominal': {'nominal', '_plan', '_materialize', '_typed_head', '_temporal_relative'},
    'sl02.nominal_lexical': {'lookup'},
    'sl02.source_frames': {'source_anchors', 'source_layouts', 'select_contract'},
    'sl02.commitment': {'scope_authority', 'repair_offset', 'affected', 'blocks'},
    'sl02.dialogue_live': {
        '_candidates', '_update', '_query_worlds', '_pending_slots', '_reconfirm_pending',
        '_change_activation', '_turn', '_d_rows', '_d_emit',
    },
    'adapters.live': {'_observe_domain', '_limit'},
}
TARGET_EXCLUSIONS = {
    ('scvc02.sources', '_lexemes_cached'), ('scvc02.teacher', 'accepts'),
    ('solver01.constraints', 'check'), ('sl01.live', '_retention_key'),
    ('solver01.validator', 'prove'), ('solver01.forest', 'get_graph'),
}
SELECTED_OUTPUT_KEYS = {
    'graph', 'status', 'answer', 'decision', 'best', 'interpretations', 'memory',
    'candidates', 'worlds', 'valid', 'proof', 'issues', 'bindings', 'support', 'hypotheses',
}
FILE_RELATIONS = {
    'scvc02.sources': 'used_knowledge', 'solver01.validator': 'verified_with',
    'solver02.scoring': 'scored_by', 'sl01.live': 'scored_by',
    'sl02.events': 'derived_from', 'sl02.commitment': 'state_read',
}


@lru_cache(maxsize=128)
def code_pin(filename):
    path = Path(filename)
    with path.open('rb') as stream:
        return file_digest(stream, 'sha256').hexdigest()


@lru_cache(maxsize=512)
def signature(code):
    count = code.co_argcount + code.co_kwonlyargcount
    if code.co_flags & 4:
        count += 1
    if code.co_flags & 8:
        count += 1
    return tuple(name for name in code.co_varnames[:count] if name not in {'self', 'cls'})


def structured(value, depth=0):
    """Bounded private view. Mark all truncation and opaque Python values."""
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else str(value)
    if depth >= 11:
        return {'view_limit': type(value).__name__}
    if isinstance(value, dict):
        items = list(value.items())
        if len(items) > 32:
            # Include semantic stop keys when the result contains a large trace.
            items = sorted(items, key=lambda row: row[0] not in SELECTED_OUTPUT_KEYS)
        result = {str(k): structured(v, depth + 1) for k, v in items[:32]}
        if len(items) > 32:
            result['view_omitted_items'] = len(items) - 32
        return result
    if isinstance(value, (tuple, list)):
        result = [structured(v, depth + 1) for v in value[:24]]
        if len(value) > 24:
            result.append({'view_omitted_items': len(value) - 24})
        return result
    if isinstance(value, (set, frozenset)):
        return structured(sorted(value, key=repr), depth + 1)
    if is_dataclass(value) and not isinstance(value, type):
        return {f.name: structured(getattr(value, f.name), depth + 1) for f in fields(value)}
    if isinstance(value, FunctionType):
        return {'callable': f'{value.__module__}.{value.__qualname__}'}
    return {'opaque_python_type': f'{type(value).__module__}.{type(value).__qualname__}'}


def mutable_lineage(value):
    # Value equality cannot associate two equal strings from different spans.
    # Interned primitives and empty tuples therefore have no identity reuse.
    return bool(value) if isinstance(value, (dict, list, tuple)) else (
        is_dataclass(value) and not isinstance(value, type)
    )


def evidence_refs(value, depth=0):
    if depth > 7:
        return set()
    if isinstance(value, str):
        if value.startswith(('OA:', 'S:', 'T:', 'COW:', 'HowNet:', 'AS-SRL:')):
            return {value}
        return set()
    if isinstance(value, dict):
        entries = list(value.values())[:24]
    elif isinstance(value, (list, tuple)):
        entries = value[:24]
    else:
        return set()
    return set().union(*(evidence_refs(item, depth + 1) for item in entries))


def compact_offsets(raw, translate):
    offsets = [i for i, char in enumerate(raw) if not char.isspace()]
    return ''.join(raw[i] for i in offsets).translate(translate), offsets


class SemanticTap:
    """Profile real call inputs/outputs. Nested-call links express invocation only."""

    def __init__(self, run_id, context, mode, *, quota=12):
        self.mode = mode
        self.trace = Trace(run_id, context)
        self.stack = []
        self.frames = {}
        self.occurrences = {}
        self.knowledge = {}
        self.queries = []
        self.call_queries = {}
        self.call_counts = Counter()
        self.kept = Counter()
        self.dropped = Counter()
        self.queries_seen = Counter()
        self.v1 = []
        self.turn = 0
        self.anchor = None
        self.prior_state = None
        self.errors = []
        self.quota = quota
        self.scope_id = 'root'

    def _node(self, kind, value, *, origin='runtime', ref=None, retain=True):
        return self.trace.obj(kind, value, origin=origin, ref=ref, retain=retain,
                              scope_id=self.scope_id)

    def _value(self, kind, actual, *, produced=False, ports=None, **kwargs):
        value = structured(actual)
        key = id(actual)
        signature = digest(value)
        if mutable_lineage(actual):
            prior = self.occurrences.get(key)
            if prior is not None and prior[0] is actual and prior[1] == signature:
                if not produced:
                    return prior[2]
                ports[prior[2]] = 'same_runtime_object_prior_occurrence'
        node = self._node(kind, value, **kwargs)
        if mutable_lineage(actual):
            self.occurrences[key] = (actual, signature, node)
        return node

    def enter_turn(self, raw, previous_state):
        from scvc02.engine import SPAN_TRANSLATION
        self.turn += 1
        self.call_counts.clear()
        self.kept.clear()
        self.dropped.clear()
        self.queries_seen.clear()
        self.occurrences.clear()
        self.knowledge.clear()
        self.scope_id = f'turn/{self.turn}'
        self.scope_definition = {'unit': 'selected frozen method boundaries',
                                 'capture_mode': self.mode, 'per_symbol_quota': self.quota,
                                 'payload_representation': 'bounded private views'}
        self.trace.scope(self.scope_id, self.scope_definition)
        self.raw_text = raw
        self.raw = self._node('original_turn', raw, ref={'turn': self.turn, 'coordinates': 'codepoint'})
        compact, self.offsets = compact_offsets(raw, SPAN_TRANSLATION)
        self.compact = compact
        base = compact.rstrip('。！？!')
        self.body = base[:-1] if base.endswith(('吗', '么')) and not base.endswith('什么') else base
        self.anchor = self._node('compact_coordinate_map', {'compact': compact, 'cp_origins': self.offsets})
        from scvc02.engine import Engine
        filename = Engine.parse.__code__.co_filename
        self.trace.event('compact span normalization', [self.raw], [self.anchor],
                         code={'symbol': 'scvc02.engine.Engine.parse', 'sha256': code_pin(filename)},
                         details={'kind': 'reconstructed_exact_offset_projection', 'turn': self.turn},
                         scope_id=self.scope_id)
        if self.prior_state is None:
            self.prior_state = self._node('session_state', previous_state, ref={'turn_before': self.turn})

    def _call_span(self, locals_):
        owner = locals_.get('self')
        surface = locals_.get('text')
        if owner is not None and isinstance(getattr(owner, 'text', None), str):
            surface = owner.text
        lo, hi = locals_.get('lo', locals_.get('start')), locals_.get('hi', locals_.get('stop'))
        if lo is None and 'anchor' in locals_:
            span = locals_['anchor']
            if isinstance(span, (tuple, list)) and len(span) == 2:
                lo, hi = span
        if surface not in (self.compact, self.body) or type(lo) is not int or type(hi) is not int:
            return None
        if not 0 <= lo < hi <= len(self.offsets):
            return None
        return {'turn': self.turn, 'compact': [lo, hi],
                'original': [self.offsets[lo], self.offsets[hi - 1] + 1],
                'original_offsets': self.offsets[lo:hi]}

    def _close(self, frame, result):
        call = self.frames.pop(frame, None)
        if call is None:
            return
        if not self.stack or self.stack[-1] != frame:
            raise RuntimeError('Call observer stack mismatch')
        self.stack.pop()
        method, code, call_input, ports, span, capture = call
        if not capture:
            return
        is_generator = bool(frame.f_code.co_flags & 32)
        opcode = frame.f_code.co_code[frame.f_lasti]
        finished = dis.opname[opcode].startswith('RETURN')
        is_yield = dis.opname[opcode].startswith('YIELD')
        details = {'turn': self.turn, 'span': span, 'call_started': True,
                   'exit': 'yield' if is_yield else 'returned' if finished else 'unwound',
                   'generator_scope': is_generator}
        shaped = structured(result)
        output = self._value('operation_result', result, produced=True, ports=ports)
        queries = self.call_queries.pop(frame, ())
        observed_refs = []
        for ref in sorted(evidence_refs(shaped))[:24]:
            if queries and frame.f_globals.get('__name__') == 'scvc02.sources':
                # This ref actually occurred in the shaped rows returned by
                # the SQL caller. A downstream proof can consume this
                # occurrence by exact evidence ID within the pinned release.
                node = self._node('observed_source_return_ref', None, origin='frozen_release',
                                  ref={'identity': ref})
                self.knowledge[ref] = node
                observed_refs.append(node)
            else:
                if ref not in self.knowledge:
                    self.knowledge[ref] = self._node('source_record_ref', None, origin='frozen_release',
                                                    ref={'identity': ref})
                ports[self.knowledge[ref]] = 'cites_source_ref'
        for query in queries:
            ports[query] = 'executed_bound_query'
        children = self._contained(result, ports)
        all_inputs = list(dict.fromkeys((call_input, *ports)))
        self.trace.event(method, all_inputs, [output, *children, *observed_refs],
                         code=code, relation=FILE_RELATIONS.get(frame.f_globals.get('__name__'), 'derived_from'),
                         details=details, ports=ports, scope_id=self.scope_id)

    def _contained(self, result, ports):
        # Link exact nested value occurrences (e.g. retained Candidate.graph),
        # never substitute a value hash for identity across calls.
        values = []
        if isinstance(result, dict):
            values = [v for k, v in result.items() if k in SELECTED_OUTPUT_KEYS]
        if isinstance(result, (tuple, list)):
            values = result[:4]
        if is_dataclass(result) and not isinstance(result, type):
            values = [getattr(result, f.name) for f in fields(result) if f.name in SELECTED_OUTPUT_KEYS]
        outputs = []
        seen = {id(result)}
        for child in values:
            if mutable_lineage(child) and id(child) not in seen:
                seen.add(id(child))
                outputs.append(self._value('operation_output_member', child, produced=True, ports=ports))
        return outputs

    def _profile(self, frame, event, arg):
        if event not in ('call', 'return') or self.anchor is None:
            return
        try:
            if event == 'return':
                return self._close(frame, arg) if frame in self.frames else None
            code = frame.f_code
            module = frame.f_globals.get('__name__')
            name = code.co_name
            if name not in POINTS.get(module, ()):
                return
            if self.mode == 'targeted' and (module, name) in TARGET_EXCLUSIONS:
                return
            method = f'{module}.{code.co_qualname}'
            self.call_counts[method] += 1
            # Late validation, acceptance and dialogue retain their own quota
            # even when a lexical or search branch caps.
            capture = self.kept[method] < self.quota
            checkpoint = {'symbol': method, 'sha256': code_pin(code.co_filename)}
            inputs, ports, span = None, {}, None
            if capture:
                local = frame.f_locals
                self.kept[method] += 1
                span = self._call_span(local)
                for key in signature(code):
                    if key in local:
                        val = (self.raw if key == 'text' and local[key] is self.raw_text else
                               self._value('operation_argument', local[key], ref={'argument': key}))
                        ports[val] = 'actual_argument'
                if span:
                    ports[self.anchor] = 'coordinates_on'
                if name in {'_context', '_update', '_query_worlds', '_turn', '_candidates'}:
                    ports[self.prior_state] = 'state_read'
                if self.stack:
                    parent_invocation = self.frames[self.stack[-1]][2]
                    if parent_invocation is not None:
                        ports[parent_invocation] = 'invoked_from'
                inputs = self._node('operation_invocation', {'symbol': method,
                    'ordinal': self.call_counts[method], 'span': span, 'turn': self.turn})
                call_ports = ports or {self.anchor: 'turn_context'}
                self.trace.event('invoke ' + method, list(call_ports), [inputs],
                                 code=checkpoint, ports=call_ports, scope_id=self.scope_id)
            else:
                self.dropped[method] += 1
            self.frames[frame] = (method, checkpoint, inputs, ports, span, capture)
            self.stack.append(frame)
        except Exception as err:
            # An observer failure must be visible in its receipt and never
            # substitute for the student exception or change its return.
            self.errors.append({'type': type(err).__name__, 'message': str(err)})

    def sql(self, database, statement, asset_sha):
        self.queries_seen[database] += 1
        if self.queries_seen[database] > self.quota:
            return
        try:
            source = self._node('sqlite_release', asset_sha, origin='frozen_release', ref={'role': database})
            query = self._node('sqlite_bound_statement', statement, origin='runtime', ref={'role': database})
            frame = next((frame for frame in reversed(self.stack)
                          if self.frames[frame][2] is not None), None)
            call = self.frames[frame] if frame is not None else None
            inputs = [source, call[2]] if call else [source, self.anchor]
            code = call[1] if call else 'sqlite3.Connection.set_trace_callback'
            event = self.trace.event('execute SQLite bound statement', inputs, [query], code=code,
                                     ports={source: 'used_knowledge'},
                                     details={'read_callback': True, 'turn': self.turn,
                                              'query_rows': 'observed later if caller materializes them'},
                                     scope_id=self.scope_id)
            self.queries.append(event)
            if frame is not None:
                self.call_queries.setdefault(frame, []).append(query)
        except Exception as err:
            self.errors.append({'type': type(err).__name__, 'message': str(err)})

    @contextmanager
    def observing(self, engine, assets):
        if sys.getprofile() is not None:
            raise RuntimeError('Run semantic telemetry in a dedicated Python process')
        installed = []
        try:
            if engine.sources:
                for database, pin in (('parent', 'source'), ('overlay', 'overlay')):
                    conn = getattr(engine.sources, database)
                    if conn is not None:
                        conn.set_trace_callback(lambda statement, db=database, key=pin:
                                                self.sql(db, statement, assets[key]))
                        installed.append(conn)
            sys.setprofile(self._profile)
            yield
        finally:
            sys.setprofile(None)
            for conn in installed:
                conn.set_trace_callback(None)

    def finish_turn(self, projection, state, completed=True, actual=None):
        context = {'turn': self.turn, 'capture': dict(self.kept), 'omitted': dict(self.dropped),
                   'sqlite_queries': dict(self.queries_seen), 'budget': projection.get('used'),
                   'coverage': projection.get('coverage'), 'scope_completed': completed,
                   'algorithm_exhausted': None, 'payload_views_bounded': True,
                   'references_in_student_process': False}
        final_nodes = []
        for kind, key in (('committed_graph', 'graph'), ('final_answer', 'answer'),
                          ('decision', 'decision'), ('ranked_candidates', 'retained')):
            final_nodes.append(self._node(kind, structured(projection.get(key)), ref={'turn': self.turn}))
        next_state = self._node('session_state', state, ref={'turn_after': self.turn})
        exact = self.occurrences.get(id(actual))
        nodes = [self.raw, self.prior_state]
        if exact is not None and exact[0] is actual:
            nodes.append(exact[2])
        self.trace.event('project executed turn', nodes, [*final_nodes, next_state],
                         code={'symbol': 'fda2.semantic.SemanticTap.finish_turn', 'sha256': code_pin(__file__)},
                         ports={self.prior_state: 'state_read'},
                         details={**context, 'exact_return_identity_consumer': len(nodes) == 3},
                         scope_id=self.scope_id)
        drops = sum(self.dropped.values()) + sum(max(0, hits - self.quota) for hits in self.queries_seen.values())
        self.trace.scope(self.scope_id, self.scope_definition, completed=completed,
                         limited=None, exhausted=None, captured=False, comparable=False,
                         drops=drops, counters={'calls': sum(self.call_counts.values()),
                                                'kept': sum(self.kept.values()),
                                                'sql': sum(self.queries_seen.values())},
                         reason='selected operations and bounded payloads; no reference in student process')
        self.prior_state = next_state
        self.v1.append(context)
        self.anchor = None

    def snapshot(self):
        return {
            'v2': self.trace.snapshot(),
            'turn_receipts': self.v1,
            'observation_errors': self.errors,
            'sqlite_events': self.queries,
        }
