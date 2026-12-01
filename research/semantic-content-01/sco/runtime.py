"""Compose SC01 content with the frozen SF01 student and EM01 invocation.

Codex, 2026-12-01. This is the isolated research entry point. It never loads
source archives, model clients, or mutable world knowledge.
"""
from dataclasses import dataclass, replace
from pathlib import Path
from types import MappingProxyType
import sys

FROZEN = Path(__file__).resolve().parents[2] / "semantic-foundation-01"
if str(FROZEN) not in sys.path:
    sys.path.insert(0, str(FROZEN))

from sfo.inject import EM01_MEMORY_SHA256, InjectionRelease, canonical_sha, chart_module, file_sha, load_native
from sfo.runtime import DiscourseProblem, Session
from sfo.runtime_lexicon import LexicalClasses

HERE = Path(__file__).resolve().parent
LEXICAL = "OA:SC01:ELU:source-lexical-and-relations"
PREDICATE = "OA:SC01:ELU:reviewed-predicates"
BASE = "OA:SC01:ELU:frozen-sf01"
DEICTIC = {form: "person" for form in ("我", "我们", "我們", "咱们", "咱們", "你", "你们", "你們", "您")}


def make_asset(native, identity, kind, evidence, dependencies=(), fingerprint=None, implementation=None,
               reject=ValueError):
    class KnowledgeAsset(native.Asset):
        ID = identity
        KIND = kind
        SOURCES = tuple(evidence)
        REQUIRES = tuple(native.Requirement(dep) for dep in dependencies)

        @classmethod
        def fingerprint(cls):
            return fingerprint

        @classmethod
        def run(cls, context, parts=(), parameters=None):
            if implementation is None:
                context.record("release_grant", asset_kind=cls.KIND, fingerprint=fingerprint)
                return cls.ID
            context.record("semantic_def", def_id=cls.ID)
            try:
                return implementation(parts, **(parameters or {}))
            except reject as error:
                raise native.Declined(str(error)) from error

    return KnowledgeAsset


@dataclass(frozen=True)
class ContentRelease:
    chart: object
    memory: object
    parent: object
    native: object
    entries: tuple
    defs: object
    lexical: object
    predicates: object
    catalogue: object
    code: object
    removed: tuple

    def __post_init__(self):
        if BASE not in self.native.active:
            raise ValueError("SC01 requires the frozen SF01 release")

    @property
    def identity(self):
        return "OA:SC01:RELEASE:" + self.native.identity

    @property
    def selected_entries(self):
        return tuple(rule for rule in self.entries if rule["grammar_id"] in self.native.active)

    def _replace(self, removed):
        active = [(key, version) for key, version in self.catalogue if key not in removed]
        native = self.memory.Release.compile(self.memory.Manifest.of(active), self.catalogue, dict(self.code))
        return ContentRelease(self.chart, self.memory, self.parent, native, self.entries, self.defs,
                              self.lexical, self.predicates, self.catalogue, self.code, removed)

    def without(self, *identities):
        if set(identities) - {key for key, _ in self.catalogue}:
            raise ValueError("cannot revoke an unknown asset")
        return self._replace(tuple(sorted(set(self.removed) | set(identities))))

    def restore(self, *identities):
        return self._replace(tuple(sorted(set(self.removed) - set(identities))))

    def receipt(self):
        return {"release_id": self.identity, "sf01_parent": self.parent.receipt["release_id"],
                "manifest": self.native.manifest.records, "inactive": dict(self.native.inactive),
                "code_and_content_hashes": dict(self.code),
                "active_grammar": len(self.selected_entries),
                "active_defs": sum(self.native.active[identity].KIND == "semantic-def"
                                   for identity in self.native.active),
                "licensed_source_group": LEXICAL if LEXICAL in self.native.active else None,
                "reviewed_predicate_group": PREDICATE if PREDICATE in self.native.active else None,
                "active_predicate_classes": sum(self.native.active[identity].KIND == "teacher-predicate-class"
                                                for identity in self.native.active),
                "lexical_cohort_id": self.lexical.cohort_id if self.lexical and LEXICAL in self.native.active else None,
                "scope": "isolated research execution; READ_ONLY"}


def publish(native_path, em01_path, lexical_path=None, *, profile="full"):
    from .grammar import entries
    from .semantic_defs import SemanticDefs

    if profile not in {"first", "full"}:
        raise ValueError("unknown release profile")
    chart = chart_module(native_path)
    native = load_native(Path(em01_path).resolve() / "memory.py", EM01_MEMORY_SHA256, "_oa_sc01_em01_memory")
    parent = InjectionRelease.compile(em01_root=em01_path)
    grammar = tuple(entries())

    predicates = None
    if profile == "full":
        from .predicates import PredicateDefsMixin, PredicateIndex

        class Definitions(PredicateDefsMixin, SemanticDefs):
            """Preserve chart handling with explicit per-sense predicate type contracts."""

        defs = Definitions(chart.Reject)
        predicates = PredicateIndex()
    else:
        defs = SemanticDefs(chart.Reject)
    lexical = None
    if lexical_path is not None:
        from .lexical import Lexicon
        lexical = Lexicon.open(lexical_path)
    names = ("runtime.py", "grammar.py", "semantic_defs.py", "lexical.py", "predicates.py")
    code = {name: file_sha(HERE / name) for name in names}
    code["sf01_release"] = parent.receipt["release_id"]
    code["chart.py"] = file_sha(Path(native_path) / "chart.py")
    code["em01/memory.py"] = EM01_MEMORY_SHA256
    if lexical is not None:
        code["lexical_release_manifest"] = file_sha(Path(lexical_path) / "manifest.json")
    if predicates is not None:
        code["predicate_content"] = canonical_sha([(name, cls.contract.record())
                                                   for name, cls in sorted(predicates.by_id.items())])

    installed = {}
    def add(identity, kind, evidence, dependencies=(), method=None, extra=None):
        installed[identity, 1] = make_asset(
            native, identity, kind, evidence, dependencies,
            canonical_sha({"key": identity, "runtime": code, "extra": extra}), method, chart.Reject)

    teacher = ("OA:SF01:TEACHER_PRODUCTION",)
    add(BASE, "frozen-prior-release", (parent.receipt["release_id"],))
    if lexical is not None:
        installed[LEXICAL, 1] = lexical.native_asset(native, identity=LEXICAL)
    if predicates is not None:
        add(PREDICATE, "teacher-predicate-batch", ("OA:SC01:TEACHER:predicate",), (BASE,))
        for identity, frame in predicates.by_id.items():
            add(identity, "teacher-predicate-class", (frame.contract.evidence_id,),
                (PREDICATE,), extra=frame.contract.record())
    seen = {}
    for rule in grammar:
        def_id = rule["def_id"]
        operation = rule["operation"]
        if def_id in seen:
            if seen[def_id] != operation:
                raise ValueError("Def identity points at two implementations")
        else:
            seen[def_id] = operation
            add(def_id, "semantic-def", rule["evidence_ids"] or teacher, (BASE,), getattr(defs, operation))
        add(rule["grammar_id"], "executable-grammar", rule["evidence_ids"] or teacher, (def_id,), extra=rule)
    catalog = MappingProxyType(installed)
    manifest = native.Manifest.of(catalog)
    release = native.Release.compile(manifest, catalog, code)
    return ContentRelease(chart, native, parent, release, grammar, defs, lexical, predicates, catalog,
                          MappingProxyType(code), ())


class ContentLattice(LexicalClasses):
    """Preserve previously reviewed senses and let additional candidates compete."""

    def __init__(self, release, entities):
        super().__init__(release.chart, entities)
        self.content = release
        self.chart = release.chart

    def lattice(self, text):
        from .grammar import install_lexical

        base = tuple(super().lattice(text))
        yield from base
        # Native licensed classes remain queryable even when an already taught
        # sense owns the chart edge for the identical span and category.
        occupied = {(edge.start, edge.end, edge.category) for edge in base}
        for edge in install_lexical(self.chart, text):
            if (edge.start, edge.end, edge.category) not in occupied:
                yield edge
        if self.content.predicates is not None and PREDICATE in self.content.native.active:
            for edge in self.content.predicates.lattice(self.chart, text):
                if edge.predicate_id in self.content.native.active:
                    yield edge
        if self.content.lexical is not None and LEXICAL in self.content.native.active:
            occupied_nominals = {(start, end) for start, end, category in occupied if category == "NP"}
            # A source type projection remains a candidate. An equally well formed
            # analysis using an already reviewed referent is preferred at search
            # ranking time. Other source senses retain equal scores to each other.
            for edge in self.content.lexical.lattice(text, self.chart, blocked=occupied_nominals):
                yield replace(edge, priority=edge.priority - 1)


class Student(Session):
    def __init__(self, release, *, prior_lexicon=None, directed_ili=None, entities=None, budget=None):
        from .grammar import compile_grammar

        self.content = release
        path = Path(release.chart.__file__).parent
        super().__init__(native_root=path, arm="COMBINED_EXPLICIT", source_lexicon=prior_lexicon,
                         directed_ili=directed_ili, entities=entities, released=release.parent, budget=budget)
        self.release_id = release.identity
        self.lexicon = ContentLattice(release, {**DEICTIC, **(entities or {})})
        self.typed = release.defs
        self._invocation = None
        self.rules = compile_grammar(release.chart, release.selected_entries, release.defs, self._invoke)

    def _invoke(self, def_id, _method, children, params):
        try:
            return self._invocation.call(def_id, "run", children, params)
        except self.content.memory.Declined as error:
            raise self.content.chart.Reject(str(error)) from error

    def analyze(self, text):
        self._invocation = self.content.memory.Invocation(self.content.native)
        result = super().analyze(text)
        trace = result["trace"]
        chart = trace.get("chart")
        selected = set(chart["trace"][-1]["best_ancestry"]) if chart else set()
        if result["status"] != "RESOLVED":
            selected = set()
        selected_def = {rule["grammar_id"]: rule["def_id"] for rule in self.content.selected_entries}
        def_ids = sorted({selected_def[rule] for rule in trace["grammar_ids_used"]}) if selected else []
        lexical_edges = [edge for edge in trace["lexical"] if edge.get("node") in selected]
        new_lex = sorted({edge["sense_id"] for edge in lexical_edges
                          if (edge.get("sense_id") or "").startswith("OA:SC01:CLASS:")})
        new_pred = sorted({edge["predicate_id"] for edge in lexical_edges
                           if (edge.get("predicate_id") or "").startswith("OA:SC01:PRED:")})
        trace["selected_class_ids"] = new_lex
        trace["selected_predicate_class_ids"] = new_pred
        trace["selected_def_ids"] = def_ids
        trace["evidence_ids"] = sorted({*trace["evidence_ids"], *evidence_in(result["semantic_ir"])})
        trace["answer_plan"]["evidence_ids"] = trace["evidence_ids"]
        for goal in result["goal_candidates"]:
            goal["evidence_ids"] = trace["evidence_ids"]
        trace["native_invocation"] = self._compact_invocations()
        trace["trace_sha256"] = canonical_sha(trace)
        return result

    def _compact_invocations(self):
        # Keep actual method outcomes beside chart ancestry. Search-time calls
        # can include valid partial analyses that are absent from the winner.
        events = self._invocation.trace
        details = []
        for event in events:
            if event["kind"] not in {"method_result", "method_rejected"}:
                continue
            started = events[event["started_at"]]
            details.append({"def_id": started["target"], "input_sha256": canonical_sha(started["args"]),
                            "output_sha256": canonical_sha(event["value"]) if "value" in event else None,
                            "status": "RETURNED" if event["kind"] == "method_result" else "REJECTED",
                            "class_method": started["method"]})
        return details

    def _reference(self, proposed, role, event, refs, last, decisions):
        resolved = super()._reference(proposed, role, event, refs, last, decisions)
        contract = event.get("frame_contract")
        if contract is not None:
            from .predicates import check_compat
            if not check_compat(resolved, role, contract, allow_missing=role in event.get("suppressed_roles", ())):
                raise DiscourseProblem("resolved_reference_violates_predicate_class", role=role)
        return resolved

    def by_id(self, identity):
        if self.content.lexical is None or LEXICAL not in self.content.native.active:
            return {"status": "UNKNOWN", "class_id": identity, "release_id": self.content.identity}
        invocation = self.content.memory.Invocation(self.content.native)
        result = invocation.call(LEXICAL, "by_class_id", identity)
        return {**result, "class_id": identity, "release_id": self.content.identity, "native_trace": invocation.trace}

    def lookup(self, surface, source_id=None):
        if self.content.lexical is None or LEXICAL not in self.content.native.active or source_id not in {None, "COW-1.1"}:
            return super().lookup(surface, source_id)
        invocation = self.content.memory.Invocation(self.content.native)
        observed = invocation.call(LEXICAL, "lookup", surface, None, None)
        native = observed["candidates"]
        if not native:
            return super().lookup(surface, source_id)
        local = self._local_senses(surface) if source_id is None else []
        candidates = native + local
        status = "AMBIGUOUS" if len(candidates) > 1 else "RESOLVED"
        ir = {"kind": "LEXICAL", "surface": surface, "span": [0, len(surface)], "senses": candidates}
        trace = {"input": surface, "reason":"source_scoped_native_class_lookup", "lexical": candidates,
                 "evidence_ids": sorted({ev for row in candidates for ev in row.get("evidence_ids", ())}),
                 "source_scope": source_id, "decisions": [], "grammar_ids_used": [],
                 "grammar_ids_considered": [], "chart": None,
                 "native_lexical_calls": [event["kind"] for event in invocation.trace]}
        return self._output(status, ir, trace, answer=("；".join(
            row.get("definition") or row.get("class_id") or row.get("sense_id") for row in candidates)))

    def relation_edges(self, source, **kwargs):
        if self.content.lexical is None or LEXICAL not in self.content.native.active:
            return ()
        return self.content.lexical.relation_edges(source, **kwargs)


def evidence_in(value):
    if isinstance(value, dict):
        for key, part in value.items():
            if key in {"evidence_ids", "predicate_evidence_ids"}:
                yield from part
            else:
                yield from evidence_in(part)
    elif isinstance(value, (tuple, list)):
        for part in value:
            yield from evidence_in(part)


def main():
    from argparse import ArgumentParser
    import json

    parser = ArgumentParser(description="Run the isolated SC01 explicit student.")
    parser.add_argument("--chart", type=Path, required=True, help="parent directory of frozen GE03 chart.py")
    parser.add_argument("--em01", type=Path, required=True, help="parent directory of frozen EM01 memory.py")
    parser.add_argument("--lexicon", type=Path, required=True, help="local verified lexical cohort directory")
    parser.add_argument("--lookup-source", choices=["COW-1.1"])
    parser.add_argument("turns", nargs="*")
    options = parser.parse_args()
    release = publish(options.chart, options.em01, options.lexicon)
    student = Student(release)
    for text in options.turns or (line.rstrip("\r\n") for line in sys.stdin):
        out = student.lookup(text, options.lookup_source) if options.lookup_source else student.analyze(text)
        print(json.dumps(out, sort_keys=True, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()

