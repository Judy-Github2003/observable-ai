"""Domain-independent trace and diagnosis primitives. Standard library only."""
# Codex, 2026-12-02: freeze context and bound label-free capture by mode.
from dataclasses import dataclass, field
from enum import Enum
import hashlib, json
from collections import Counter
from typing import Iterable


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode('utf-8')).hexdigest()


@dataclass(frozen=True, init=False)
class RunContext:
    """Fixed runtime inputs. Reference labels belong to a separate evaluator."""

    _snapshot: str

    def __init__(self, input_sha256: str, runtime: str, assets: dict[str, str],
                 policy: dict, *, release=None, route=None, session_sha256=None, turn=0):
        if not _sha256(input_sha256) or (session_sha256 is not None and not _sha256(session_sha256)):
            raise ValueError('expected SHA-256 for input and optional initial session')
        if not isinstance(runtime, str) or not runtime or type(turn) is not int or turn < 0:
            raise ValueError('invalid runtime or turn')
        if not isinstance(assets, dict) or not all(
            isinstance(k, str) and k and _sha256(v) for k, v in assets.items()
        ):
            raise ValueError('expected named assets with SHA-256')
        if not isinstance(policy, dict) or any(
            value is not None and (not isinstance(value, str) or not value)
            for value in (release, route)
        ):
            raise ValueError('invalid run policy, release or route')
        snapshot = canonical({
            'input_sha256': input_sha256, 'runtime': runtime, 'assets': assets,
            'policy': policy, 'release': release, 'route': route,
            'session_sha256': session_sha256, 'turn': turn,
        })
        object.__setattr__(self, '_snapshot', snapshot)

    def receipt(self):
        return json.loads(self._snapshot)

    @property
    def turn(self):
        return self.receipt()['turn']

    @property
    def invariant_hash(self):
        return hashlib.sha256(self._snapshot.encode('utf-8')).hexdigest()


def _sha256(value):
    return (isinstance(value, str) and len(value) == 64
            and all(char in '0123456789abcdef' for char in value))


class State(str, Enum):
    PASS = 'PASS'
    FAIL = 'FAIL_IN_DECLARED_SCOPE'
    UNKNOWN = 'UNKNOWN'
    NA = 'NOT_APPLICABLE'


@dataclass(frozen=True)
class Stage:
    id: str
    depends: tuple[str, ...] = ()


@dataclass(frozen=True)
class Observation:
    stage: str
    state: State
    code: str
    scope: str
    refs: tuple[str, ...] = ()
    # A FAIL is an observed failed condition, NOT a causal attribution.
    def __post_init__(self):
        if not isinstance(self.state, State):
            raise ValueError('state must be a State')
        if not self.stage or not self.code or not self.scope:
            raise ValueError('empty observation identity or scope')
        if self.state in (State.PASS, State.FAIL) and not self.refs:
            raise ValueError('observed pass/fail requires evidence references')


class Pipeline:
    """A DAG of prerequisites for one task/route; alternative routes are separate views."""
    def __init__(self, stages: Iterable[Stage]):
        seq = tuple(stages)
        if not seq or any(
            not isinstance(stage, Stage) or not stage.id
            or len(set(stage.depends)) != len(stage.depends) for stage in seq
        ):
            raise ValueError('pipeline needs named stages with distinct prerequisites')
        self.stages = {s.id: s for s in seq}
        if len(self.stages) != len(seq):
            raise ValueError('duplicate stage')
        pending = set(self.stages)
        order = []
        while pending:
            ready = sorted(k for k in pending if set(self.stages[k].depends) <= set(order))
            if not ready:
                raise ValueError('cycle or missing stage dependency')
            order.extend(ready)
            pending.difference_update(ready)
        self.order = tuple(order)
        self.ancestors = {}
        for s in self.order:
            parents = self.stages[s].depends
            self.ancestors[s] = set(parents).union(*(self.ancestors[p] for p in parents))

    def frontier(self, observations):
        """Return minimal observed failures and whether prerequisite visibility is incomplete.

        A downstream fail is not a second primary failure when an ancestor already fails.
        UNKNOWN is never silently converted to FAIL. Multiple independent blockers survive.
        """
        obs = tuple(observations)
        rows = {o.stage: o for o in obs}
        if len(rows) != len(obs) or set(rows) - self.stages.keys():
            raise ValueError('duplicate/unknown observation stage')
        failing = {k for k, o in rows.items() if o.state == State.FAIL}
        result = []
        for k in self.order:
            if k not in failing or failing & self.ancestors[k]:
                continue
            unknown = sorted(p for p in self.ancestors[k]
                             if p not in rows or rows[p].state == State.UNKNOWN)
            result.append({'stage': k, 'code': rows[k].code,
                           'scope': rows[k].scope, 'refs': list(rows[k].refs),
                           'unobserved_prerequisites': unknown,
                           'certainty': 'PROVISIONAL' if unknown else 'OBSERVED_FRONTIER'})
        return result


@dataclass
class Recorder:
    """Bounded, label-free telemetry. Private by default; no arbitrary text field.

    Store opaque IDs or hashes, not raw input/label data. Counters continue after cap.
    An omitted event does not demonstrate absence. Completion must be declared separately.
    """
    run_id: str
    case_id: str
    enabled: bool = True
    cap: int = 2000
    mode: str = field(default='full', kw_only=True)
    context: RunContext | None = field(default=None, kw_only=True)
    events: list = field(default_factory=list, init=False)
    totals: Counter = field(default_factory=Counter, init=False)
    dropped: Counter = field(default_factory=Counter, init=False)
    omitted: Counter = field(default_factory=Counter, init=False)
    items: Counter = field(default_factory=Counter, init=False)
    completed: set = field(default_factory=set, init=False)
    limits: set = field(default_factory=set, init=False)
    serial: int = field(default=0, init=False)
    _event_prefix: str = field(init=False, repr=False)

    def __post_init__(self):
        if type(self.cap) is not int or self.cap < 0 or not self.run_id or not self.case_id:
            raise ValueError('invalid recorder identity or cap')
        if self.mode not in {'off', 'counters', 'full'} or type(self.enabled) is not bool:
            raise ValueError('invalid recorder mode')
        if self.context is not None and not isinstance(self.context, RunContext):
            raise ValueError('invalid run context')
        if not self.enabled:
            self.mode = 'off'
        self.enabled = self.mode != 'off'
        self._event_prefix = f'{self.run_id}:{self.case_id}'
        if self.context is not None:
            self._event_prefix += f':{self.context.turn}:{self.context.invariant_hash[:16]}'

    def emit(self, stage, kind, code, *, object_id=None, parent_ids=(), ref_ids=(), count=1,
             route=None, lane=None, span=None):
        if not self.enabled:
            return None
        if (not all(isinstance(value, str) and value for value in (stage, kind, code))
                or type(count) is not int or count < 1):
            raise ValueError('invalid event')
        if span is not None and (not isinstance(span, (list, tuple)) or len(span) != 2
                                 or any(type(i) is not int for i in span)
                                 or not 0 <= span[0] <= span[1]):
            raise ValueError('span must be ordered nonnegative offsets')
        for value in (object_id, route, lane):
            if value is not None and (not isinstance(value, str) or not value):
                raise ValueError('event identities must be nonempty strings')
        keep = self.mode == 'full' and len(self.events) < self.cap
        if keep:
            refs, parents = list(ref_ids), list(parent_ids)
            if not all(isinstance(ref, str) and ref for ref in refs + parents):
                raise ValueError('event references must be nonempty strings')
        self.items[stage] += count
        self.serial += 1
        self.totals[stage] += 1
        if self.mode == 'counters':
            self.omitted[stage] += 1
            return None
        if not keep:
            self.dropped[stage] += 1
            return None
        event_id = f'{self._event_prefix}:{self.serial}'
        event = {'event_id': event_id, 'stage': stage, 'kind': kind, 'code': code,
                 'object_id': object_id, 'parent_ids': parents, 'ref_ids': refs, 'count': count}
        if route is not None:
            event['route'] = route
        if lane is not None:
            event['lane'] = lane
        if span is not None:
            event['span'] = list(span)
        self.events.append(event)
        return event_id

    def mark_limit(self, stage):
        if self.enabled:
            self.limits.add(stage)

    def finish_stage(self, stage):
        if self.enabled:
            self.completed.add(stage)

    def visibility(self, stage):
        if not self.enabled or stage not in self.completed:
            return 'UNOBSERVED_OR_OPEN'
        if self.mode == 'counters' or self.dropped[stage] or stage in self.limits:
            return 'BOUNDED'
        return 'COMPLETE_DECLARED_STAGE'

    def receipt(self):
        payload = canonical(self.events)
        return {'schema_version': 'fda.trace.v1', 'run_id': self.run_id, 'case_id': self.case_id,
                'enabled': self.enabled, 'mode': self.mode, 'cap': self.cap, 'totals': dict(self.totals),
                'items': dict(self.items), 'dropped': dict(self.dropped), 'omitted': dict(self.omitted),
                'completed': sorted(self.completed), 'limits': sorted(self.limits),
                'context': self.context.receipt() if self.context is not None else None,
                'context_sha256': self.context.invariant_hash if self.context is not None else None,
                'events': json.loads(payload),
                'events_sha256': hashlib.sha256(payload.encode('utf-8')).hexdigest(), 'privacy': 'LOCAL_ONLY'}


def presence(items, predicate, *, visibility):
    """Three-valued matching. None means not observed, NOT an empty domain."""
    if items is None:
        return State.UNKNOWN, 'NOT_OBSERVED'
    if any(predicate(x) for x in items):
        return State.PASS, 'MATCH_OBSERVED'
    if visibility == 'COMPLETE_DECLARED_STAGE':
        return State.FAIL, 'NO_MATCH_IN_DECLARED_DOMAIN'
    return State.UNKNOWN, 'NO_MATCH_OBSERVED_BOUNDED'
