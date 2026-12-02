"""Codex, 2026-12-02. Retain explicit operation dependencies and observation limits."""
from collections import Counter, defaultdict, deque
from copy import deepcopy
import hashlib
import json
import re


VERSION = "fda.provenance.v2"
HASH = re.compile(r"^[a-f0-9]{64}$")
OCCURRENCE_ORDER = "code_point_half_open"
REQUIRED_SCOPE = ("completed", "exhausted", "limited", "captured", "comparable")


def digest(value):
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(data.encode("utf8")).hexdigest()


def _sha(value):
    return isinstance(value, str) and HASH.fullmatch(value) is not None


def _ids(items):
    return list(dict.fromkeys(items))


class Trace:
    """One execution graph. Object content and occurrence have separate identities."""

    def __init__(self, run_id, context):
        if not isinstance(run_id, str) or not run_id:
            raise ValueError("run_id must identify an individual execution")
        if hasattr(context, "receipt"):
            context = context.receipt()
        self.context = deepcopy(dict(context))
        if self.context.get("run_id", run_id) != run_id:
            raise ValueError("conflicting run_id")
        self.context["run_id"] = run_id
        self._prefix = digest(run_id)[:24]
        self.nodes = {}
        self.events = {}
        self.edges = []
        self.scopes = {}
        self._occurrences = set()
        self.scope("root", "execution envelope")

    def scope(self, scope_id, definition, *, completed=None, exhausted=None, limited=None,
              captured=None, comparable=None, drops=0, counters=None, reason=None):
        if not scope_id or not isinstance(definition, (str, dict)) or not definition:
            raise ValueError("scope requires a name and definition")
        former = self.scopes.get(scope_id)
        if former and former["definition"] != definition:
            raise ValueError("scope definition changed")
        self.scopes[scope_id] = {
            "id": scope_id, "definition": deepcopy(definition), "completed": completed, "exhausted": exhausted,
            "limited": limited, "captured": captured, "comparable": comparable, "drops": drops,
            "counters": deepcopy(counters or {}), "reason": reason,
        }
        return scope_id

    def obj(self, kind, value, *, scope_id="root", origin="runtime", ref=None, occurrence=None,
            retain=False):
        self._require_scope(scope_id)
        if not kind or not origin:
            raise ValueError("object requires kind and origin")
        if occurrence is not None:
            key = digest([scope_id, kind, occurrence])
            if key in self._occurrences:
                raise ValueError("duplicate explicit occurrence")
            self._occurrences.add(key)
        identity = f"{self._prefix}:n:{len(self.nodes) + 1}"
        row = {"id": identity, "kind": kind, "scope_id": scope_id, "content_sha256": digest(value),
               "origin": origin, "ref": deepcopy(ref), "occurrence": deepcopy(occurrence)}
        if retain:
            # Callers opt in for synthetic evidence or a private sidecar.
            row["value"] = deepcopy(value)
        self.nodes[identity] = row
        return identity

    def import_object(self, trace_id, remote_node, *, scope_id="root"):
        """Pin an existing node without copying its payload into the importing process."""
        if not trace_id or not _sha(remote_node["content_sha256"]):
            raise ValueError("cross-process links require an exact content pin")
        ref = {"run_id": trace_id, "node_id": remote_node["id"], "content_sha256": remote_node["content_sha256"]}
        local = self.obj(remote_node["kind"], ref, scope_id=scope_id, origin="external", ref=ref)
        self.nodes[local]["content_sha256"] = remote_node["content_sha256"]
        return local

    def event(self, operation, inputs, outputs, *, code, scope_id="root", relation="derived_from",
              reason=None, details=None, ports=None, status="executed"):
        self._require_scope(scope_id)
        if not operation or not status:
            raise ValueError("operation and status are required")
        inputs, outputs = _ids(inputs), _ids(outputs)
        if set(inputs) & set(outputs):
            raise ValueError("operation may not mutate an occurrence in place")
        if set(inputs + outputs) - self.nodes.keys():
            raise ValueError("dangling operation port")
        if isinstance(code, str):
            code = {"symbol": code, "sha256": None}
        if not isinstance(code, dict) or not code.get("symbol"):
            raise ValueError("operation requires owning code symbol")
        ports = dict(ports or {})
        if set(ports) - set(inputs + outputs):
            raise ValueError("relation supplied for an undeclared port")
        item = len(self.events) + 1
        identity = f"{self._prefix}:e:{item}"
        row = {"id": identity, "operation": operation, "scope_id": scope_id,
               "code_symbol": code["symbol"], "code_sha256": code.get("sha256"),
               "inputs": inputs, "outputs": outputs, "sequence": item, "reason": reason,
               "status": status, "details": deepcopy(details or {})}
        self.events[identity] = row
        self.edges.extend({"from": node, "to": identity, "relation": ports.get(node, relation),
                           "event_id": identity} for node in inputs)
        self.edges.extend({"from": identity, "to": node, "relation": ports.get(node, relation),
                           "event_id": identity} for node in outputs)
        return identity

    def _require_scope(self, scope_id):
        if scope_id not in self.scopes:
            raise ValueError("undeclared scope: " + str(scope_id))

    def snapshot(self):
        value = deepcopy({"schema_version": VERSION, "context": self.context,
                          "nodes": list(self.nodes.values()), "events": list(self.events.values()),
                          "edges": self.edges, "scopes": list(self.scopes.values())})
        return {**value, "sha256": digest(value)}

    def validate(self, **kwargs):
        return verify(self.snapshot(), **kwargs)


def _index(items, name):
    mapping = {}
    for row in items:
        key = row["id"]
        if not key or key in mapping:
            raise ValueError(f"empty or duplicate {name} ID: {key}")
        mapping[key] = row
    return mapping


def verify(trace, *, external=None, expected=None):
    """Verify the envelope and return separately reported evidence gaps."""
    if trace.get("schema_version") != VERSION:
        raise ValueError("wrong schema version")
    if digest({key: value for key, value in trace.items() if key != "sha256"}) != trace.get("sha256"):
        raise ValueError("trace content hash differs")
    context = trace["context"]
    if not context.get("run_id"):
        raise ValueError("missing run identity")
    for key, value in (expected or {}).items():
        if context.get(key) != value:
            raise ValueError(f"context pin differs: {key}")
    gaps = Counter()
    for key in ("input_sha256", "runtime_sha256"):
        if context.get(key) is None:
            gaps[f"context/{key}"] += 1
        elif not _sha(context[key]):
            raise ValueError(f"invalid context pin: {key}")
    for key in ("assets", "code_versions"):
        if any(not _sha(value) for value in context.get(key, {}).values()):
            raise ValueError(f"invalid {key} SHA")
    nodes = _index(trace["nodes"], "object")
    events = _index(trace["events"], "event")
    scopes = _index(trace["scopes"], "scope")
    if nodes.keys() & events.keys() or "root" not in scopes:
        raise ValueError("overlapping IDs or missing root scope")
    for scope in scopes.values():
        if not isinstance(scope.get("definition"), (str, dict)) or not scope["definition"] or any(
            key not in scope or (scope[key] is not None and type(scope[key]) is not bool)
            for key in REQUIRED_SCOPE
        ):
            raise ValueError("invalid scope declaration")
        if type(scope.get("drops")) is not int or scope["drops"] < 0:
            raise ValueError("invalid scope drop count")
        if scope["captured"] is True and scope["drops"]:
            raise ValueError("scope claims complete capture despite drops")
        if scope["exhausted"] is True and (scope["limited"] is True or scope["completed"] is False):
            raise ValueError("scope claims exhaustion despite limits")
        if scope["drops"] or scope["captured"] is False:
            gaps["scope/incomplete_capture"] += 1
    for row in nodes.values():
        if not _sha(row["content_sha256"]) or row["scope_id"] not in scopes:
            raise ValueError("invalid object content SHA or scope")
        if "value" in row and digest(row["value"]) != row["content_sha256"]:
            raise ValueError("retained object payload differs")
        if row["origin"] == "external":
            ref = row["ref"]
            if not ref["run_id"] or not ref["node_id"] or ref["content_sha256"] != row["content_sha256"]:
                raise ValueError("invalid external object pin")
            source = (external or {}).get(ref["run_id"])
            if source is None:
                gaps["external/unresolved"] += 1
            elif source["context"]["run_id"] != ref["run_id"] or not any(
                item["id"] == ref["node_id"] and item["content_sha256"] == ref["content_sha256"]
                for item in source["nodes"]
            ):
                raise ValueError("external object is dangling or altered")
    declarations = set()
    producers = {}
    code_versions = context.get("code_versions", {})
    for sequence, row in enumerate(events.values(), 1):
        if row["scope_id"] not in scopes or row["sequence"] != sequence:
            raise ValueError("event scope or sequence differs")
        code_hash = row["code_sha256"]
        pinned = code_versions.get(row["code_symbol"])
        if pinned is not None and code_hash != pinned:
            raise ValueError("event code version differs from the run pin")
        if code_hash is None:
            gaps["event/unpinned_code"] += 1
        elif not _sha(code_hash):
            raise ValueError("invalid event code version")
        for key, output in (("inputs", False), ("outputs", True)):
            identities = row[key]
            if len(identities) != len(set(identities)) or set(identities) - nodes.keys():
                raise ValueError("duplicate or dangling event port")
            for node in identities:
                if output:
                    if node in producers or nodes[node]["origin"] == "external":
                        raise ValueError("immutable occurrence has multiple producers")
                    producers[node] = sequence
                    declarations.add((row["id"], node, row["id"]))
                else:
                    declarations.add((node, row["id"], row["id"]))
    for row in events.values():
        if any(producers.get(node, 0) >= row["sequence"] for node in row["inputs"]):
            raise ValueError("backward-time dependency, cycle or in-place mutation")
    observed = set()
    for edge in trace["edges"]:
        key = (edge["from"], edge["to"], edge["event_id"])
        if key in observed or key not in declarations or not edge.get("relation"):
            raise ValueError("duplicate, dangling or undeclared edge")
        observed.add(key)
    if observed != declarations:
        raise ValueError("missing declared edge")
    return {"ok": True, "nodes": len(nodes), "events": len(events), "edges": len(observed),
            "scopes": len(scopes), "evidence_gaps": dict(gaps)}


validate = verify


def match_status(scope, matches):
    """State the strongest supported claim about this declared comparison domain."""
    if matches:
        return "MATCH_OBSERVED"
    if scope["completed"] is False:
        return "NOT_EXECUTED" if scope.get("reason") == "NOT_EXECUTED" else "EXECUTION_INCOMPLETE"
    if scope["comparable"] is False:
        return "REFERENCE_INCOMPARABLE"
    if scope["drops"] or scope["captured"] is False:
        return "TRACE_INCOMPLETE"
    if scope["limited"] is True:
        return "SEARCH_LIMITED"
    if (scope["completed"] is True and scope["exhausted"] is True and scope["captured"] is True
            and scope["comparable"] is True and scope["limited"] is False):
        return "NO_MATCH_IN_DECLARED_DOMAIN"
    return "UNLOCALIZED"


def walk(trace, start, *, forward=False):
    verify(trace)
    items = {row["id"]: row for row in trace["nodes"] + trace["events"]}
    if start not in items:
        raise KeyError(start)
    graph = defaultdict(list)
    for edge in trace["edges"]:
        origin, target = (edge["from"], edge["to"]) if forward else (edge["to"], edge["from"])
        graph[origin].append(target)
    pending = deque([start])
    visited = {}
    while pending:
        current = pending.popleft()
        if current not in visited:
            visited[current] = items[current]
            pending.extend(graph[current])
    event_ids = {row["id"] for row in visited.values() if "operation" in row}
    return {"items": list(visited.values()), "edges": [
        edge for edge in trace["edges"] if edge["event_id"] in event_ids
        and edge["from"] in visited and edge["to"] in visited
    ], "meaning": "observed_dependency_reachability"}


def explain(trace, target):
    branch = walk(trace, target)
    events = {row["id"]: row for row in branch["items"] if "operation" in row}
    failed = {identity for identity, row in events.items() if row["status"] in {"failed", "blocked"}}
    incoming = defaultdict(list)
    for edge in branch["edges"]:
        incoming[edge["to"]].append(edge["from"])
    frontier = []
    for identity in sorted(failed, key=lambda item: events[item]["sequence"]):
        pending = deque(incoming[identity])
        seen = set()
        while pending:
            node = pending.popleft()
            if node not in seen:
                seen.add(node)
                pending.extend(incoming[node])
        if not seen & failed:
            frontier.append(events[identity])
    scopes = {row["scope_id"] for row in branch["items"]}
    return {"target": target, "frontier": frontier, "reachable": len(branch["items"]),
            "scopes": [row for row in trace["scopes"] if row["id"] in scopes],
            "grade": "OBSERVED" if frontier else "UNLOCALIZED",
            "meaning": "minimal observed failed operations; existence of an intervention is assessed separately"}


def walk_linked(runs, run_id, target, *, forward=False):
    """Traverse exact imports across evidence files. Unavailable sources remain gaps."""
    peers = {}
    for snapshot in runs:
        key = snapshot["context"]["run_id"]
        if key in peers:
            raise ValueError("duplicate run identity across evidence streams")
        peers[key] = snapshot
    items = {}
    incident = defaultdict(list)
    gaps = []
    edges = []
    for key, snapshot in peers.items():
        verify(snapshot, external=peers)
        for row in snapshot["nodes"] + snapshot["events"]:
            items[key, row["id"]] = row
            if row.get("origin") == "external":
                ref = row["ref"]
                if ref["run_id"] not in peers:
                    gaps.append({"at": [key, row["id"]], "ref": ref})
                else:
                    edges.append(((ref["run_id"], ref["node_id"]), (key, row["id"]), "imported_as"))
        edges.extend(((key, row["from"]), (key, row["to"]), row["relation"]) for row in snapshot["edges"])
    for left, right, relation in edges:
        source, destination = (left, right) if forward else (right, left)
        incident[source].append(destination)
    predecessors = Counter(right for _, right, _ in edges)
    children = defaultdict(list)
    for left, right, _ in edges:
        children[left].append(right)
    acyclic = deque(node for node in items if not predecessors[node])
    ordered = 0
    while acyclic:
        node = acyclic.popleft()
        ordered += 1
        for successor in children[node]:
            predecessors[successor] -= 1
            if predecessors[successor] == 0:
                acyclic.append(successor)
    if ordered != len(items):
        raise ValueError("cycle across imported operation dependencies")
    start = (run_id, target)
    if start not in items:
        raise KeyError(start)
    queue = deque([start])
    visited = {}
    while queue:
        node = queue.popleft()
        if node not in visited:
            visited[node] = items[node]
            queue.extend(incident[node])
    return {"items": [{"run_id": key, **row} for (key, _), row in visited.items()],
            "edges": [{"from": a, "to": b, "relation": rel} for a, b, rel in edges
                      if a in visited and b in visited],
            "unresolved_imports": [gap for gap in gaps if tuple(gap["at"]) in visited],
            "meaning": "observed_dependency_reachability"}
