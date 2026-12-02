"""Codex, 2026-12-02: intern SCVC02 graphs while keeping each span derivation."""

from dataclasses import asdict, dataclass, field
from hashlib import sha256
import json


def _digest(value):
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False,
                         separators=(",", ":")).encode()
    return sha256(encoded).hexdigest()


@dataclass(frozen=True, slots=True)
class Derivation:
    route: str
    construction: str
    evidence: tuple[str, ...]
    premises: tuple[str, ...]
    score: int
    complete: bool
    uncertain: bool
    lane: str


@dataclass(slots=True)
class PackedAlternative:
    graph_id: str
    span: tuple[int, int]
    derivations: dict[Derivation, None] = field(default_factory=dict)

    @property
    def leader(self):
        return min(self.derivations, key=lambda d: (
            not d.complete, d.uncertain, -d.score, d.route, d.construction, d.evidence, d.premises, d.lane
        ))


@dataclass(frozen=True, slots=True)
class _Ref:
    identity: str


class _PackingDepth(ValueError):
    pass


class PackedForest:
    """One structural graph per key and independent explanations per span."""

    def __init__(self, max_alternatives=1024, max_nodes=16384):
        if max_alternatives < 1 or max_nodes < 1:
            raise ValueError("forest limits must be positive")
        self.max_alternatives = max_alternatives
        self.max_nodes = max_nodes
        self._graphs = {}
        self._buckets = {}
        self._alternatives = 0
        self._duplicates = 0
        self._shared_nodes = 0
        self.omissions = []
        self.truncated = False

    @staticmethod
    def _encode(value, pending, visited, active, depth=0):
        # Dictionary keys encode named roles; array order encodes semantic
        # operator order. Occurrence evidence is tracked on the derivation.
        if not isinstance(value, (list, tuple, dict)):
            if value is None or isinstance(value, (str, int, float, bool)):
                return value
            raise ValueError("graph values must be JSON")
        ident = id(value)
        if ident in visited:
            return visited[ident]
        if ident in active:
            raise ValueError("graph is cyclic")
        if depth >= 96:
            raise _PackingDepth("graph exceeds maximum packing depth")
        active.add(ident)
        if isinstance(value, dict):
            if not all(isinstance(key, str) for key in value):
                raise ValueError("graph keys must be strings")
            contents = tuple((k, PackedForest._encode(v, pending, visited, active, depth + 1))
                             for k, v in value.items())
            # Preserve first insertion order when reconstructing a legacy session
            # payload, while ignoring that order in structural equality.
            serialized = sorted((k, PackedForest._wire(v)) for k, v in contents)
            tag = "object"
        else:
            contents = tuple(PackedForest._encode(v, pending, visited, active, depth + 1)
                             for v in value)
            serialized = [PackedForest._wire(v) for v in contents]
            tag = "array"
        ref = _Ref(_digest((tag, serialized)))
        pending.setdefault(ref.identity, (tag, contents))
        visited[ident] = ref
        active.remove(ident)
        return ref

    @staticmethod
    def _wire(value):
        return ("ref", value.identity) if isinstance(value, _Ref) else ("value", value)

    def note_omission(self, reason, *, route=None, span=None, graph_id=None,
                      incomplete=True, score=None, construction=None):
        self.omissions.append({"reason": reason, "route": route, "span": span,
                               "graph_id": graph_id, "score": score,
                               "construction": construction, "incomplete": incomplete})
        self.truncated |= incomplete

    def add(self, graph, *, route, span, construction, evidence=(), score=0,
            complete=False, uncertain=False, premises=(), lane="primary"):
        span = tuple(span)
        if len(span) != 2 or not 0 <= span[0] < span[1]:
            raise ValueError("packing requires a nonempty normalized span")
        pending = {}
        try:
            if not isinstance(graph, dict):
                raise ValueError("root must be a graph object")
            ref = self._encode(graph, pending, {}, set())
        except _PackingDepth:
            self.note_omission("forest_depth_budget", route=route, span=span,
                               construction=construction, score=score)
            return None
        except (TypeError, ValueError):
            self.note_omission("unpackable_graph", route=route, span=span,
                               construction=construction, score=score, incomplete=False)
            return None
        bucket = self._buckets.get(span, {})
        packed = bucket.get(ref.identity)
        derivation = Derivation(route, construction, tuple(sorted(set(evidence))), tuple(premises),
                                score, complete, uncertain, lane)
        if packed is not None:
            packed.derivations.setdefault(derivation, None)
            self._duplicates += 1
            return packed
        new_nodes = pending.keys() - self._graphs.keys()
        reason = None
        if self._alternatives == self.max_alternatives:
            reason = "forest_alternative_budget"
        elif len(self._graphs) + len(new_nodes) > self.max_nodes:
            reason = "forest_node_budget"
        if reason:
            # Insertion is atomic. A dropped root cannot leave partial nodes
            # occupying the budget or masquerade as a searched alternative.
            self.note_omission(reason, route=route, span=span, graph_id=ref.identity,
                               score=score, construction=construction)
            return None
        self._shared_nodes += len(pending) - len(new_nodes)
        self._graphs.update((key, pending[key]) for key in new_nodes)
        packed = PackedAlternative(ref.identity, span, {derivation: None})
        self._buckets.setdefault(span, {})[ref.identity] = packed
        self._alternatives += 1
        return packed

    def get_graph(self, forest_id):
        def unpack(ref):
            if not isinstance(ref, _Ref):
                return ref
            tag, contents = self._graphs[ref.identity]
            if tag == "array":
                return [unpack(part) for part in contents]
            return {key: unpack(value) for key, value in contents}

        return unpack(_Ref(forest_id))

    def ranked(self, span):
        result = []
        for packed in self._buckets.get(tuple(span), {}).values():
            leader = packed.leader
            routes = sorted({d.route for d in packed.derivations})
            result.append({
                "graph": self.get_graph(packed.graph_id),
                "routes": routes,
                "construction": leader.construction,
                "evidence": sorted({e for d in packed.derivations for e in d.evidence}),
                "score": leader.score,
                "complete": leader.complete, "uncertain": leader.uncertain,
                "forest_id": packed.graph_id,
                "derivations": [asdict(d) for d in packed.derivations],
            })
        return sorted(result, key=lambda row: (
            not row["complete"], row["uncertain"], -row["score"], row["forest_id"]
        ))

    def snapshot(self):
        return {
            "span_buckets": len(self._buckets),
            "alternatives": self._alternatives,
            "interned_nodes": len(self._graphs),
            "equivalent_derivations_packed": self._duplicates,
            "shared_nodes_reused": self._shared_nodes,
            "derivations": sum(len(a.derivations) for bucket in self._buckets.values()
                               for a in bucket.values()),
            "truncated": self.truncated,
            "max_alternatives": self.max_alternatives,
            "max_nodes": self.max_nodes,
            "omissions": list(self.omissions),
        }
