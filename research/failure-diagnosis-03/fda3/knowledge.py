"""Codex, 2026-12-02. Capture actual returned rows and versioned runtime cache ancestry."""
from collections import Counter, defaultdict
from contextlib import contextmanager
from dataclasses import asdict, is_dataclass
from functools import lru_cache, wraps
from hashlib import file_digest, sha256
import json
from pathlib import Path
import re
import sys


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def fingerprint(value):
    return sha256(canonical(value).encode()).hexdigest()


def file_sha(path):
    with Path(path).open("rb") as source:
        return file_digest(source, "sha256").hexdigest()


def code_ref(function):
    original = getattr(function, "__wrapped__", function)
    return {"symbol": f"{original.__module__}:{original.__qualname__}", "sha256": code_pin(original.__code__.co_filename)}


@lru_cache(maxsize=64)
def code_pin(path):
    return file_sha(path)


def returned_primary_key(statement, params, row):
    """Recognize exact owning projections. Unrecognized columns never invent a row ID."""
    statement = " ".join(statement.lower().split())
    if statement.startswith("select query,body from knowledge "):
        body = json.loads(row[1])
        return ("knowledge", (body["record_id"],), (body["record_id"], *body["evidence_ids"]))
    if statement.startswith("select form,identity,category,evidence from lexical "):
        return ("lexical", (row[0], row[1]), (row[1], row[3]))
    if statement.startswith("select source,pattern,examples,support from contract ") and len(params) == 2:
        return ("contract", (params[0], params[1], row[0], row[1]), tuple(json.loads(row[2])))
    if statement.startswith("select key,pattern,examples,support from contract where kind='micls_context'"):
        return ("contract", ("micls_context", row[0], "MICLS", row[1]), tuple(json.loads(row[2])))
    return None


class CursorTap:
    def __init__(self, cursor, returned, finished):
        self.cursor = cursor
        self.returned = returned
        self.finished = finished

    def __iter__(self):
        return self

    def __next__(self):
        try:
            row = next(self.cursor)
        except StopIteration:
            self.finished()
            raise
        self.returned(row)
        return row

    def fetchone(self):
        row = self.cursor.fetchone()
        if row is None:
            self.finished()
        else:
            self.returned(row)
        return row

    def fetchall(self):
        rows = self.cursor.fetchall()
        for row in rows:
            self.returned(row)
        self.finished()
        return rows

    def __getattr__(self, name):
        return getattr(self.cursor, name)


class SqlTap:
    def __init__(self, connection, observer, slot, asset_sha):
        if connection.execute("PRAGMA query_only").fetchone() != (1,):
            raise ValueError("FDA knowledge tap requires a readonly connection")
        self.connection, self.observer, self.slot, self.asset_sha = connection, observer, slot, asset_sha

    def execute(self, statement, parameters=()):
        cursor = self.connection.execute(statement, parameters)
        # Only observe SELECT in connected frozen code; PRAGMAs are setup checks.
        if statement.lstrip().upper().startswith("SELECT "):
            caller = sys._getframe(1)
            code = {"symbol": caller.f_globals["__name__"] + ":" + caller.f_code.co_qualname,
                    "sha256": code_pin(caller.f_code.co_filename)}
            return self.observer.query(cursor, self.slot, self.asset_sha, statement, tuple(parameters), code)
        return cursor

    def __getattr__(self, name):
        return getattr(self.connection, name)


class SourceObserver:
    """Observe an exclusive engine process. Equal text cannot stand in for an occurrence."""
    def __init__(self, trace, pins, release):
        self.trace, self.pins, self.release = trace, dict(pins), release
        self.default = code_ref(type(self).query)
        self.entries = {}
        self.counters = Counter()
        self.rows = []
        self.refs = defaultdict(list)
        self.used = set()
        self.input_node = None
        self.turn = 0
        self.scope = "root"
        self.query_records = []
        self.trials = []
        self.return_objects = {}
        self.available_origins = set()
        self.visible_lexemes = {}
        self.activations = {}
        self.observed_senses = Counter()
        self.final_nodes = []
        self.row_recipient_edges = 0
        self.pending_errors = []

    def obj(self, kind, value, *, origin="STUDENT_NATURAL", retain=False):
        return self.trace.obj(kind, value, origin=origin, scope_id=self.scope, retain=retain)

    def emit(self, name, inputs, outputs, *, relation="DERIVED_FROM", code=None, details=None):
        return self.trace.event(name, list(dict.fromkeys(inputs)), list(outputs), relation=relation,
                                code=code or self.default, scope_id=self.scope, details=details or {})

    def start(self, text, stage):
        self.turn += 1
        self.scope = f"knowledge/turn/{self.turn}"
        self.definition = {"scope": "actual SQL rows and selected runtime consumer operations",
                           "stage": stage, "version": self.release}
        self.trace.scope(self.scope, self.definition)
        self.input_node = self.obj("INPUT", text)
        self.call_start = len(self.query_records)
        self.row_start = len(self.rows)
        self.use_start = set(self.used)
        self.mark = self.counters.copy()
        self.final_nodes = []
        self.available_origins.clear()
        self.visible_lexemes.clear()

    def finish(self):
        current_queries = self.query_records[self.call_start:]
        receipt = {"queries": len(current_queries), "fetched_rows": len(self.rows) - self.row_start,
                   "exhausted_queries": sum(item["exhausted"] for item in current_queries),
                   "exhausted_zero_results": sum(item["exhausted"] and not item["returned"]
                                                 for item in current_queries),
                   "rows_with_exact_key": sum(item["key_known"] for item in self.rows[self.row_start:]),
                   "returned_without_observed_use": sum(row["node"] not in self.used
                                                        for row in self.rows[self.row_start:]),
                   "used_row_occurrences": len(self.used - self.use_start),
                   **dict(self.counters - self.mark)}
        self.trace.scope(self.scope, self.definition, completed=True, captured=not self.pending_errors,
                         comparable=None, exhausted=None, counters=receipt,
                         reason="Runtime choice bounded; missing consumer evidence does not prove lack of use.")
        self.trials.append(receipt)
        return receipt

    def query(self, cursor, slot, asset, template, parameters, code):
        query = {"db_slot": slot, "asset_sha256": asset, "template_sha256": fingerprint(template),
                 "parameters_sha256": fingerprint(parameters)}
        node = self.obj("SQL_LOOKUP", query, retain=True)
        version = self.obj("SOURCE_ASSET", {"sha256": asset, "release": self.release}, retain=True)
        inputs = [version] + ([self.input_node] if self.input_node else [])
        self.emit("actual_sql_execute", inputs, [node], relation="LOOKED_UP", details=query, code=code)
        receipt = {"query": node, "exhausted": False, "returned": 0}
        self.query_records.append(receipt)

        def returned(row):
            try:
                key = returned_primary_key(template, parameters, row)
            except (IndexError, KeyError, TypeError, ValueError):
                key = None
            value = {"row_sha256": fingerprint(row), "key_known": key is not None,
                     "primary_key": fingerprint([asset, key[0], key[1]]) if key else None}
            observed = self.obj("SOURCE_ROW", value, retain=True)
            active = self.activations.get(value["primary_key"])
            sources = [node] + ([active] if active else [])
            self.emit("actual_sql_return", sources, [observed], relation="RETURNED_SOURCE_ROW", code=code,
                      details={"identification": "EXACT_KEY" if key else "KEY_UNOBSERVED"})
            receipt["returned"] += 1
            self.rows.append({"node": observed, **value})
            self.available_origins.add(observed)
            if key:
                for ref in set(key[2]):
                    self.refs[ref].append(observed)

        def finished():
            receipt["exhausted"] = True

        return CursorTap(cursor, returned, finished)

    def _origins(self, result):
        """Return only explicit pinned identity matches and exact held objects."""
        sources = set()
        if isinstance(result, (tuple, list)):
            for item in result:
                actual = self.return_objects.get(id(item))
                if actual is not None and actual[0] is item:
                    sources.update(actual[1])
                refs = [item] if isinstance(item, str) else list(item.get("evidence", ())) if isinstance(item, dict) else ()
                for ref in refs:
                    peers = self.available_origins.intersection(self.refs[ref])
                    if len(peers) == 1:
                        sources.update(peers)
        return sources

    def fetch_lexemes(self, function):
        @wraps(function)
        def wrapped(*args, **kwargs):
            start = len(self.rows)
            result = function(*args, **kwargs)
            new_rows = {row["node"] for row in self.rows[start:]}
            for values in result.values():
                for value in values:
                    origins = new_rows.intersection(self.refs[value.key])
                    if len(origins) != 1:
                        continue
                    output = self.obj("KNOWLEDGE_RECORD", {"record_key_sha256": fingerprint(value.key),
                                                           "release": self.release})
                    self.emit("lexeme_projection", sorted(origins), [output], relation="DERIVED_FROM",
                              code=code_ref(function))
                    self.return_objects[id(value)] = (value, {output, *origins})
            return result
        return wrapped

    def cache(self, function, label):
        @wraps(function)
        def wrapped(*args, **kwargs):
            key = (label, fingerprint([args, kwargs]))
            before = function.cache_info()
            result = function(*args, **kwargs)
            after = function.cache_info()
            hit = after.hits == before.hits + 1
            if not hit and after.misses != before.misses + 1:
                raise RuntimeError("unrecognized access count in exclusive cache")
            self.counters[label + ("/hit" if hit else "/miss")] += 1
            current = self.entries.get(key)
            value_pin = self._result_pin(result)
            trustworthy = True
            details = {"key_sha256": key[1], "lookup": label, "release": self.release,
                       "turn": self.turn, "hit": hit}
            if not hit:
                origins = self._origins(result)
                output = self.obj("CACHE_ENTRY", {**details, "creation_run": self.trace.context["run_id"],
                                                  "creation_operation": label,
                                                  "result_sha256": value_pin}, retain=True)
                self.emit("cache_fill", sorted(origins) or [self.input_node], [output], relation="DERIVED_FROM",
                          code=code_ref(function), details=details)
                # Hold exact result identity so an unrelated invalidation or replacement cannot silently pass.
                self.entries[key] = (self.release, output, result, self.turn, value_pin, origins)
            elif current and current[2] is result and current[0] == self.release and current[4] == value_pin:
                _, created, _, origin_turn, _, origins = current
                self.available_origins.update(origins)
                output = self.obj("CACHE_HIT", {**details, "cache_entry_id": created}, retain=True)
                self.emit("cache_hit", [created], [output], relation="CACHE_HIT_FROM", code=code_ref(function),
                          details={**details, "creation_turn": origin_turn})
                self.counters["cache/linked_hit"] += 1
            else:
                trustworthy = False
                state = ("CACHE_VERSION_MISMATCH" if current and current[0] != self.release else
                         "CACHE_PAYLOAD_MISMATCH" if current and current[4] != value_pin else "CACHE_PROVENANCE_UNKNOWN")
                output = self.obj("OBSERVATION_GAP", {**details, "reason": state}, retain=True)
                self.emit("cache_hit_unresolved", [], [output], relation="OBSERVATION_GAP",
                          code=code_ref(function), details=details)
                self.counters[state] += 1
            for value in result:
                held = self.return_objects.get(id(value))
                if held and held[0] is value and trustworthy:
                    self.visible_lexemes[id(value)] = (value, {*held[1], output})
            return result
        wrapped.cache_info = function.cache_info

        def clear():
            entries = [value[1] for key, value in self.entries.items() if key[0] == label]
            function.cache_clear()
            for key in tuple(self.entries):
                if key[0] == label:
                    self.entries.pop(key)
            if entries:
                receipt = self.obj("CACHE_INVALIDATION", {"operation": label, "turn": self.turn}, retain=True)
                self.emit("cache_invalidation", entries, [receipt], code=code_ref(function))
                self.counters["cache/invalidated_entries"] += len(entries)

        wrapped.cache_clear = clear
        return wrapped

    @staticmethod
    def _result_pin(result):
        return fingerprint([asdict(item) if is_dataclass(item) else item for item in result])

    def _profile(self, frame, event, arg):
        if event != "return" or self.input_node is None:
            return
        name, module = frame.f_code.co_name, frame.f_globals.get("__name__")
        try:
            if name == "nominal" and module == "scvc02.engine":
                own_lexemes = {sense.key: sense for sense in frame.f_locals.get("source", ())}
                for item in arg or ():
                    sense = own_lexemes.get(item.graph.get("sense"))
                    match = self.visible_lexemes.get(id(sense))
                    if match and match[0] is sense:
                        output = self.obj("CANDIDATE", item.graph)
                        self.emit("select_lexical_record_for_nominal", sorted(match[1]), [output],
                                  code={"symbol": module + ".Analysis.nominal", "sha256": code_pin(frame.f_code.co_filename)},
                                  relation="USED_AS_INPUT")
                        self.used.update(match[1])
                        self.counters["candidate/object_consumption"] += 1
                        self.observed_senses[sense.key] += 1
                        self.return_objects[id(item)] = (item, {output, *match[1]})
            elif name == "choose" and module == "solver02.scoring" and isinstance(arg, dict):
                ranked = frame.f_locals["ranked"][:2]
                inputs = [self.input_node]
                for row in ranked:
                    parents = self._origins(row.get("evidence", ()))
                    candidate = self.obj("RANKED_CANDIDATE", {"identifier": row.get("candidate_id"),
                                                              "score": row["score"], "graph": row["graph"]})
                    # Candidate-specific explicit evidence IDs, limited by the pinned identity join.
                    self.emit("candidate_evidence_ids", sorted(parents), [candidate], relation="CITES_SOURCE_RECORD",
                              code={"symbol": module + ".choose", "sha256": code_pin(frame.f_code.co_filename)})
                    self.row_recipient_edges += len(parents)
                    self.used.update(parents)
                    inputs.append(candidate)
                decision = self.obj("DECISION", arg)
                self.emit("actual_choose", inputs, [decision], relation="DATA_INPUT",
                          code={"symbol": module + ".choose", "sha256": code_pin(frame.f_code.co_filename)})
                self.final_nodes.append(decision)
                self.counters["decision/observed"] += 1
                self.counters["decision/sql_cited_inputs"] += len(inputs) > 1 and any(
                    self._origins(row.get("evidence", ())) for row in ranked)
        except Exception as error:
            self.pending_errors.append(type(error).__name__)

    @contextmanager
    def attach(self, engine):
        if sys.getprofile():
            raise RuntimeError("knowledge observation requires an isolated Python profile")
        patches = []

        def patch(owner, name, value):
            exists = name in vars(owner)
            old = vars(owner).get(name)
            setattr(owner, name, value)
            patches.append((owner, name, exists, old))

        sources = engine.sources
        try:
            for slot, pin in (("parent", "source"), ("overlay", "overlay")):
                db = getattr(sources, slot)
                if db is not None:
                    patch(sources, slot, SqlTap(db, self, slot, self.pins[pin]))
            patch(sources, "_fetch_lexemes", self.fetch_lexemes(sources._fetch_lexemes))
            for owner, kind in ((sources, "_lexemes_cached"), (sources, "contracts"), (sources, "support"),
                                (engine, "source_lexemes"), (engine, "source_support")):
                patch(owner, kind, self.cache(getattr(owner, kind), kind))
            sys.setprofile(self._profile)
            yield self
        finally:
            sys.setprofile(None)
            for owner, name, exists, old in reversed(patches):
                if exists:
                    setattr(owner, name, old)
                else:
                    delattr(owner, name)


def source_id_namespace(ref):
    """Only used for aggregate audit labels, never to construct object ancestry."""
    match = re.search(r"(?:COW-1\.1|HOWNET-OPEN|UD-CHINESE-GSD|AS-SRL|SC02)", ref)
    return match.group() if match else "other"
