"""SC02 research student through the frozen SC01 and EM01 entry points.

Codex, 2026-12-02. Students only read the compiled release database.
"""
from argparse import ArgumentParser
from dataclasses import dataclass
from functools import lru_cache
import json
from pathlib import Path
import sys

from . import semantics
from .requests import lexical_request
from .store import CATEGORIES, KnowledgeIndex, digest, file_sha, normalize, prerequisites

OLD = Path(__file__).resolve().parents[2] / "semantic-content-01"
if str(OLD) not in sys.path:
    sys.path.insert(0, str(OLD))

from sco.runtime import Student as PriorStudent, make_asset, publish as publish_prior

LEXICAL_CLASSES = {"LEXICAL_SENSE_CLASS", "LEXEME_CLASS", "MORPHEME_CLASS"}


class SenseClass:
    """A source sense owns its definition, POS, evidence and scoped semantic tests."""

    @classmethod
    def describe(cls):
        return {"class_id": cls.ID, "sense_id": cls.SENSE, "form": cls.FORM, "pos": cls.POS,
                "definition": cls.DEFINITION, "sememe_names": list(cls.SEMEMES),
                "evidence_ids": cls.EVIDENCE, "definition_scheme": cls.SCHEME}

    @classmethod
    def supports(cls, constraints):
        if not constraints:
            return None
        return set(constraints) <= set(cls.SEMEMES)


@lru_cache(maxsize=2048)
def materialize(identity, native, form, pos, definition, sememes, evidence, scheme):
    return type("LexicalSense_" + identity.rpartition(":")[2], (SenseClass,), {
        "ID": identity, "SENSE": native, "FORM": form, "POS": pos, "DEFINITION": definition,
        "SEMEMES": sememes, "EVIDENCE": evidence, "SCHEME": scheme,
    })


def as_sense(record):
    data = record["semantic_payload"]
    branches = data.get("definition_tree", ())
    sememes = tuple(sorted({node["name"] for branch in branches for node in branch if node.get("name")}))
    return materialize(record["record_id"], data.get("native_sense_id"), data.get("form"),
                       data.get("pos"), data.get("definition"), sememes, tuple(record["evidence_ids"]),
                       data.get("definition_scheme"))


def lexical_answer(records, constraints=()):
    if not records:
        return {"status": "UNKNOWN", "selected": None, "classes": [], "rejected": []}
    classes = [as_sense(record) for record in records]
    annotated = []
    applicable = []
    for candidate in classes:
        decision = candidate.supports(constraints)
        info = candidate.describe()
        info["supports_explicit_constraints"] = decision
        annotated.append(info)
        if decision is not False:
            applicable.append(candidate)
    selected = applicable[0] if len(applicable) == 1 else None
    return {"status": "RESOLVED" if selected else "AMBIGUOUS" if applicable else "UNKNOWN",
            "selected": selected.describe() if selected else None,
            "classes": annotated, "rejected": [candidate.ID for candidate in classes if candidate not in applicable]}


@dataclass(frozen=True)
class ResearchRelease:
    prior: object
    store: KnowledgeIndex
    native: object
    hashes: dict
    bundle_asset: str

    @property
    def identity(self):
        return "OA:SC02:RELEASE:" + self.native.identity

    def receipt(self):
        counts = self.store.counts()
        return {"release_id": self.identity, "parent_id": self.prior.identity,
                "native_manifest": self.native.manifest.records, "active_new_by_category": counts,
                "active_new_records": sum(counts.values()), "data_and_code_sha256": self.hashes,
                "native_active_assets": len(self.native.active),
                "batches": [row for row in self.store.receipts if row["batch_id"] in self.store.batches],
                "changes_world_state": False, "student_model_network_providers": []}


def research_release(prior, path, *, batches=None, db_hash=None):
    store = KnowledgeIndex(path, batches)
    native = prior.memory
    known = prior.catalogue
    catalog = {(identity, version): contract for (identity, version), contract in known.items()
               if identity in prior.native.active}
    code = {"activation_db": db_hash or file_sha(path), "sc02_runtime": file_sha(Path(__file__)),
            "sc02_store": file_sha(Path(__file__).with_name("store.py")), "prior": prior.identity}
    release_assets = []
    for batch in store.receipts:
        if batch["batch_id"] not in store.batches:
            continue
        identity = "OA:SC02:ELU:" + batch["batch_id"]
        release_assets.append(identity)
        catalog[identity, 1] = make_asset(
            native, identity, "source-semantic-batch", batch["input_hashes"],
            dependencies=tuple("OA:SC02:ELU:" + dep for dep in prerequisites(batch)),
            fingerprint=batch["output_hashes"][0])
    # Pin the actual interpretation code beside storage and activation identity.
    code["sc02_semantics"] = file_sha(Path(semantics.__file__))
    code["sc02_chinese_query"] = file_sha(Path(__file__).with_name("requests.py"))
    for module_name in ("sources_annotation.py", "sources_grammar.py", "sources_extra_sentence.py",
                        "sources_crosswoz_sentence.py"):
        path = Path(__file__).resolve().parents[1] / module_name
        if path.exists():
            code[module_name] = file_sha(path)
    operations = {
        "relation_direction": semantics.directed,
        "context_sense": semantics.context_sense,
        "project_source": semantics.project,
        "unify_grammar": semantics.use_grammar,
        "match_valency": semantics.observed_slots,
        "validate_char_span": semantics.compare_offsets,
        "within_scope": semantics.same_scope,
        "compose_linked": semantics.linked_evidence,
    }
    def operation_id(name):
        return "OA:SC02:DEF:" + name

    for name, function in operations.items():
        op_id = operation_id(name)
        def execute(parts, function=function):
            return function(*parts)
        catalog[op_id, 1] = make_asset(
            native, op_id, "semantic-def", (code["sc02_semantics"],),
            fingerprint=digest([code["sc02_semantics"], name]), implementation=execute)

    batch_asset = "OA:SC02:DEF:source-knowledge-access"

    class SemanticAccess(native.Asset):
        ID = batch_asset
        KIND = "semantic-def"
        SOURCES = (code["sc02_runtime"], code["activation_db"])
        REQUIRES = tuple(native.Requirement(key) for key in
                         [*release_assets, *(operation_id(name) for name in operations)])

        @classmethod
        def fingerprint(cls):
            return digest([code, cls.ID, sorted(release_assets)])

        @classmethod
        def by_id(cls, context, identity):
            row = store.by_id(identity)
            context.record("knowledge_identity", record_id=identity, found=bool(row),
                           batch=row["batch_id"] if row else None)
            return row

        @classmethod
        def using_lexical_sememes(cls, context, form, constraints, source):
            rows = store.find(form, kind="LEXICAL_SENSE_CLASS", source=source, limit=129)
            if len(rows) > 128:
                return {"status": "AMBIGUOUS", "selected": None, "reason": "candidate_limit", "classes": []}
            result = lexical_answer(rows, constraints)
            context.record("lexical_sememe_contract", constraints=constraints,
                           record_ids=[row["record_id"] for row in rows],
                           evidence_ids=[ev for row in rows for ev in row["evidence_ids"]])
            return result

        @classmethod
        def evidence_query(cls, context, query, kind, source, language):
            rows = store.find(query, kind=kind, source=source, language=language)
            context.record("knowledge_projection", key=query, scope=kind, queried_source=source,
                           matched_record_ids=[row["record_id"] for row in rows])
            return rows

        @classmethod
        def apply_record(cls, context, name, identity, extra):
            row = store.by_id(identity)
            if row is None:
                return None
            context.record("selected_active_semantic_record", record_id=identity, batch=row["batch_id"],
                           source=row["source_lineage"][0]["source_id"], evidence_ids=row["evidence_ids"])
            return context.call(operation_id(name), "run", (row, *extra), {})

        @classmethod
        def apply_pair(cls, context, left, right):
            a, b = store.by_id(left), store.by_id(right)
            if a is None or b is None:
                return {"status": "UNKNOWN", "reason": "inactive_or_missing_evidence"}
            return context.call(operation_id("compose_linked"), "run", (a, b), {})

        @classmethod
        def using_context(cls, context, form, text):
            rows = store.find(form, kind="WSD_CONTEXT_OBSERVATION", source="MICLS", limit=2000)
            return context.call(operation_id("context_sense"), "run", (rows, form, text), {})

    catalog[batch_asset, 1] = SemanticAccess
    release = native.Release.compile(native.Manifest.of(catalog), catalog, code)
    if batch_asset not in release.active or any(key not in release.active for key in release_assets):
        store.connection.close()
        raise ValueError("native Release activation rejected semantic batches")
    return ResearchRelease(prior, store, release, code, batch_asset)


class Student(PriorStudent):
    def __init__(self, release, **context):
        super().__init__(release.prior, **context)
        self.research = release
        self.release_id = release.identity

    def run_explicit(self, operation, *args):
        invocation = self.content.memory.Invocation(self.research.native)
        data = invocation.call(self.research.bundle_asset, operation, *args)
        return {"result": data, "release_id": self.research.identity, "native_trace": invocation.trace}

    def knowledge_by_id(self, identity):
        return self.run_explicit("by_id", identity)

    def knowledge(self, query, *, kind=None, source=None, language=None):
        if kind is not None and kind not in CATEGORIES:
            raise ValueError("unknown semantic record kind")
        return self.run_explicit("evidence_query", normalize(query), kind, source, language)

    def lexical_senses(self, form, *, sememes=(), source="HOWNET-OPEN"):
        return self.run_explicit("using_lexical_sememes", form, tuple(sememes), source)

    def typed_evidence(self, identity):
        return self.run_explicit("apply_record", "project_source", identity, ())

    def relation_direction(self, identity, left, right, namespace):
        return self.run_explicit("apply_record", "relation_direction", identity, (left, right, namespace))

    def grammar_on_graph(self, identity, graph):
        return self.run_explicit("apply_record", "unify_grammar", identity, (graph,))

    def verify_predicate(self, identity, predicate, offered):
        return self.run_explicit("apply_record", "match_valency", identity, (predicate, offered))

    def compose_evidence(self, left, right):
        return self.run_explicit("apply_pair", left, right)

    def contextual_sense(self, form, text):
        return self.run_explicit("using_context", form, text)

    def analyze(self, text):
        parsed = lexical_request(text)
        if parsed is None:
            return super().analyze(text)
        form, constraints = parsed
        response = self.lexical_senses(form, sememes=constraints)
        result = response["result"]
        if result["selected"]:
            answer = result["selected"]["definition"]
        elif result["classes"]:
            answer = "这个词有多个候选义项，请补充义原约束。"
        else:
            answer = "当前研究词库没有足够证据确定这个义项。"
        return {"status": result["status"], "answer": answer, "model_calls": 0,
                "semantic_ir": {"kind": "LEXICAL", "surface": form, "selected": result["selected"]},
                "trace": {"input": text, "span": [text.index(form), text.index(form) + len(form)],
                          "native_invocation": response["native_trace"], "release_id": response["release_id"],
                          "evidence_ids": [e for row in result["classes"] for e in row["evidence_ids"]]}}

    def lookup(self, surface, source_id=None):
        if source_id != "HOWNET-OPEN":
            return super().lookup(surface, source_id)
        result = self.lexical_senses(surface)
        return {"status": result["result"]["status"], "answer": "；".join(
                    data["definition"] for data in result["result"]["classes"]),
                "semantic_ir": {"kind": "LEXICAL", "surface": surface, **result["result"]},
                "trace": {"input": surface, "span": [0, len(surface)], "native_invocation": result["native_trace"],
                          "release_id": result["release_id"]}}


def inherited_paths(root):
    return (root / "build/grammar-engine-03/worktree/experiments/grammar-engine-03/student",
            root / "build/executable-memory-01/worktree/experiments/executable-memory-01/prototype",
            root / "build/semantic-content-01/private/lex-batch-0003")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--release-db", type=Path, required=True)
    parser.add_argument("--release-manifest", type=Path)
    parser.add_argument("--sense")
    parser.add_argument("--sememe", action="append", default=[])
    parser.add_argument("--record-id")
    parser.add_argument("--query")
    parser.add_argument("--kind")
    parser.add_argument("--source")
    parser.add_argument("turns", nargs="*")
    args = parser.parse_args()
    expected = json.loads(args.release_manifest.read_bytes()) if args.release_manifest else None
    if expected is not None and expected["data_and_code_sha256"]["activation_db"] != file_sha(args.release_db):
        raise ValueError("pinned activation database changed")
    release = research_release(publish_prior(*inherited_paths(args.project)), args.release_db)
    if expected is not None and expected["release_id"] != release.identity:
        release.store.connection.close()
        raise ValueError("compiled Release id differs")
    try:
        student = Student(release)
        if args.sense is not None:
            values = [student.lexical_senses(args.sense, sememes=args.sememe, source=args.source or "HOWNET-OPEN")]
        elif args.record_id is not None:
            values = [student.knowledge_by_id(args.record_id)]
        elif args.query is not None:
            values = [student.knowledge(args.query, kind=args.kind, source=args.source)]
        else:
            values = [student.analyze(text) for text in args.turns]
        for value in values:
            print(json.dumps(value, ensure_ascii=False, allow_nan=False))
    finally:
        release.store.connection.close()


if __name__ == "__main__":
    main()
