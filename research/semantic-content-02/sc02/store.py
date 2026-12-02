"""Transactional, versioned SC02 batches over an indexed local knowledge store.

Codex, 2026-12-02. Read-only student releases authenticate exact data snapshots.
"""
from argparse import ArgumentParser
from collections import Counter
from contextlib import closing
from hashlib import file_digest, sha256
from importlib import import_module
import json
from pathlib import Path
import sqlite3
from time import perf_counter
import unicodedata

MODULE = Path(__file__).resolve().parents[1]
BUILD = "build/semantic-content-02"
SCHEMA = MODULE / "schemas"
DATE = "2026-12-02"
PREFIXES = {
    "LEXICAL": "LEXEME_CLASS LEXICAL_SENSE_CLASS MORPHEME_CLASS LEXICAL_ATTRIBUTE WSD_CONTEXT_OBSERVATION",
    "RELATION": "DIRECTED_LEXICAL_RELATION SEMEME_RELATION CONCEPT_RELATION DOMAIN_MEMBERSHIP CROSS_RESOURCE_MAPPING",
    "PREDICATE": "PREDICATE_SENSE_CLASS VALENCY_FRAME PREDICATE_OCCURRENCE ARGUMENT_BINDING SELECTION_CONSTRAINT",
    "GRAMMAR": "GRAMMAR_ABSTRACTION GRAMMAR_APPLICATION CONSTRUCTION_INSTANCE",
    "SENTENCE": "SENTENCE_SEMANTIC_VIEW SEMANTIC_DEPENDENCY_GRAPH COMPOSITION_RESULT TEACHER_SEMANTIC_ANNOTATION",
    "EVENT_DISCOURSE": "EVENT_INSTANCE EVENT_ARGUMENT EVENT_RELATION DISCOURSE_EDU DISCOURSE_RELATION COREFERENCE_LINK FACTIVITY_ASSERTION",
    "DIALOGUE": "DIALOGUE_ACT DIALOGUE_STATE_UPDATE DIALOGUE_REFERENCE_UPDATE TOPIC_TRANSITION DIALOGUE_REPAIR",
}
CATEGORIES = {kind: category for category, kinds in PREFIXES.items() for kind in kinds.split()}
DDL = """
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS batch (
    id TEXT PRIMARY KEY, digest TEXT NOT NULL, total INTEGER NOT NULL,
    detail TEXT NOT NULL
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS knowledge (
    id TEXT PRIMARY KEY, signature TEXT NOT NULL UNIQUE, kind TEXT NOT NULL,
    category TEXT NOT NULL, source TEXT NOT NULL, language TEXT NOT NULL,
    query TEXT NOT NULL, batch_id TEXT NOT NULL REFERENCES batch(id),
    origin TEXT NOT NULL, body TEXT NOT NULL
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS knowledge_query ON knowledge(query, kind, source, id);
CREATE INDEX IF NOT EXISTS knowledge_source_kind ON knowledge(source, kind, id);
CREATE INDEX IF NOT EXISTS knowledge_batch ON knowledge(batch_id, id);
CREATE INDEX IF NOT EXISTS knowledge_category ON knowledge(category, id);
"""


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))


def digest(value):
    return sha256(canonical(value).encode()).hexdigest()


def file_sha(path):
    with path.open("rb") as source:
        return file_digest(source, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                    encoding="utf-8", newline="\n")


def record_id(kind, source, key):
    return f"OA:SC02:{kind}:{source}:{digest([source, str(key)])[:32]}"


def normalize(value):
    return unicodedata.normalize("NFC", value.strip())


def connect(path, read_only=True):
    if read_only:
        return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    db = sqlite3.connect(path)
    db.executescript(DDL)
    return db


def source_digests(project):
    old = MODULE.with_name("semantic-resource-02")
    manifest = read(old / "DOWNLOAD_MANIFEST.json")
    local = read(old / "evidence/LOCAL_INVENTORY_SUMMARY.json")
    authoritative = {}
    for receipt in manifest["receipts"]:
        if receipt["result"] not in {"DOWNLOADED", "LOCAL_REUSED"}:
            continue
        for file in receipt["files"]:
            authoritative[(receipt["resource_id"], file["sha256"])] = (file["path"], file["bytes"])
    for source, file in local["foundation_normalized"].items():
        if file["status"] == "SHA_MATCH":
            authoritative[(source, file["sha256"])] = (file["path"], file["bytes"])
    supplement = MODULE / "evidence/SUPPLEMENTARY_SOURCES.json"
    if supplement.exists():
        for source in read(supplement):
            key = (source["source_id"], source["sha256"])
            authoritative[key] = (source["path"], source["bytes"])
    return authoritative


class InputProofs:
    def __init__(self, project):
        self.project = project
        self.pins = source_digests(project)
        self.verified = set()

    def require(self, source, checksum):
        key = (source, checksum)
        if key not in self.verified:
            if key not in self.pins:
                raise ValueError(f"undeclared source hash {source} {checksum}")
            relative, size = self.pins[key]
            actual = (self.project / relative).resolve()
            if not actual.is_relative_to(self.project) or actual.stat().st_size != size or file_sha(actual) != checksum:
                raise ValueError(f"pinned source bytes differ {source} {relative}")
            self.verified.add(key)


def prepare(row, batch, release, proofs):
    kind, source, key = row["kind"], row["source"], row["key"]
    if (not isinstance(key, str) or not key.strip() or not row["payload"]
            or not normalize(row["query"]) or CATEGORIES[kind] != batch["category"]):
        raise ValueError(f"incomplete or mismatched record {source} {kind}: {key!r}")
    proofs.require(source, row["file_sha"])
    origin = row.get("origin", "SOURCE_NORMALIZED")
    teacher = row.get("teacher")
    if origin == "TEACHER_CURATED" and (not teacher or not all(teacher.get(k) for k in
            ("provider", "prompt_sha256", "output_sha256", "review_state"))):
        raise ValueError("teacher-curated provenance is unverified")
    evidence = "OA:SC02:EVIDENCE:" + digest([source, row["version"], row["file_sha"], key])
    identity = record_id(kind, source, key)
    lineage = {"source_id": source, "source_version": row["version"],
               "native_record_id": key, "source_file_sha256": row["file_sha"],
               "source_split": row.get("split"), "document_or_dialogue_id": row.get("group"),
               "span": row.get("span")}
    links = [record_id(*reference) if not isinstance(reference, str) else reference
             for reference in row.get("dependencies", ())]
    result = {"record_id": identity, "record_kind": kind, "version": "1.0.0",
              "language_profile": row["language"], "content_origin": origin,
              "status": "ACTIVE", "semantic_payload": row["payload"], "source_lineage": [lineage],
              "evidence_ids": [evidence], "rights_state": row.get("rights_state", "LOCAL_ONLY"),
              "student_release_id": release, "batch_id": batch["batch_id"],
              "dependencies": links, "created_by": "Codex", "created_at": DATE, "teacher_provenance": teacher}
    if result["rights_state"] not in {"LOCAL_ONLY", "PUBLIC_ALLOWED"}:
        raise ValueError("source rights do not allow activation")
    signature = digest([kind, row["language"], row.get("semantic_key") or [source, key, row["payload"]]])
    return result, signature


def activate(db, records, batch_id, category, limit, validator, batch_validator, proofs, previous):
    if db.execute("SELECT 1 FROM batch WHERE id=?", (batch_id,)).fetchone():
        raise ValueError(f"batch already exists: {batch_id}")
    release = "OA:SC02:RELEASE:" + digest([previous, batch_id, category, limit])
    header = {"batch_id": batch_id, "category": category}
    counts, sources, languages, kinds = Counter(), Counter(), Counter(), Counter()
    duplicate, activated, inspected = 0, 0, 0
    inputs, required_batches, stable = set(), set(), sha256()
    started = perf_counter()
    db.execute("BEGIN IMMEDIATE")
    try:
        db.execute("INSERT INTO batch VALUES(?,?,?,?)", (batch_id, "INCOMPLETE", 0, "{}"))
        for row in records:
            inspected += 1
            result, signature = prepare(row, header, release, proofs)
            validator.validate(result)
            for dependency in result["dependencies"]:
                parent = db.execute("SELECT batch_id FROM knowledge WHERE id=?", (dependency,)).fetchone()
                if not parent:
                    raise ValueError(f"missing dependency {dependency} for {result['record_id']}")
                if parent[0] != batch_id:
                    required_batches.add(parent[0])
            body = canonical(result)
            inserted = db.execute("INSERT INTO knowledge VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING", (
                result["record_id"], signature, row["kind"], category, row["source"], row["language"],
                normalize(row["query"]), batch_id, result["content_origin"], body,
            )).rowcount
            if not inserted:
                collision = db.execute("SELECT signature FROM knowledge WHERE id=?", (result["record_id"],)).fetchone()
                if collision is not None and collision[0] != signature:
                    raise ValueError(f"canonical ID collision {result['record_id']}")
                duplicate += 1
                continue
            activated += 1
            stable.update(body.encode())
            stable.update(b"\n")
            counts[result["content_origin"]] += 1
            sources[f"{row['source']}@{row['version']}"] += 1
            languages[row["language"]] += 1
            kinds[row["kind"]] += 1
            inputs.add(row["file_sha"])
            if activated == limit:
                break
        if activated == 0:
            db.rollback()
            return None
        payload_sha = stable.hexdigest()
        detail = dict(header, input_hashes=sorted(inputs), output_hashes=[payload_sha],
                      record_count=inspected, unique_record_count=activated, activated_count=activated,
                      source_counts=dict(sources), origin_counts=dict(counts), release_id=release,
                      created_at=DATE, quarantined_count=0, rejected_count=0,
                      notes=[f"duplicate_semantic_or_native_rows={duplicate}",
                             f"languages={canonical(languages)}", f"kinds={canonical(kinds)}",
                             f"required_batches={canonical(sorted(required_batches))}"])
        batch_validator.validate(detail)
        db.execute("UPDATE batch SET digest=?,total=?,detail=? WHERE id=?",
                   (payload_sha, activated, canonical(detail), batch_id))
        db.commit()
        print(canonical({**detail, "elapsed_seconds": round(perf_counter() - started, 3)}), flush=True)
        return detail
    except BaseException:
        db.rollback()
        raise


def batch_receipt(db):
    receipts = [read_row for (body,) in db.execute("SELECT detail FROM batch ORDER BY id")
                if (read_row := json.loads(body))]
    return receipts


def prerequisites(batch):
    prefix = "required_batches="
    return next((tuple(json.loads(note.removeprefix(prefix))) for note in batch["notes"]
                 if note.startswith(prefix)), ())


class KnowledgeIndex:
    def __init__(self, path, batches=None):
        self.path = path
        self.connection = connect(path)
        self.connection.row_factory = sqlite3.Row
        self.receipts = batch_receipt(self.connection)
        self.batches = frozenset(batches) if batches is not None else frozenset(r["batch_id"] for r in self.receipts)
        if self.batches - {r["batch_id"] for r in self.receipts}:
            raise ValueError("research manifest has unknown batch")
        permitted = set(self.batches)
        while True:
            closure = {row["batch_id"] for row in self.receipts if row["batch_id"] in permitted
                       and set(prerequisites(row)) <= permitted}
            if closure == permitted:
                break
            permitted = closure
        self.batches = frozenset(permitted)

    def by_id(self, identity):
        row = self.connection.execute("SELECT body,batch_id FROM knowledge WHERE id=?", (identity,)).fetchone()
        return json.loads(row["body"]) if row and row["batch_id"] in self.batches else None

    def find(self, query, kind=None, source=None, language=None, limit=32):
        where = ["query=?"]
        parameters = [normalize(query)]
        for column, value in (("kind", kind), ("source", source), ("language", language)):
            if value is not None:
                where.append(f"{column}=?")
                parameters.append(value)
        clauses = " AND ".join(where)
        data = self.connection.execute(f"SELECT body,batch_id FROM knowledge WHERE {clauses} ORDER BY kind,source,id",
                                       parameters)
        output = []
        for row in data:
            if row["batch_id"] in self.batches:
                output.append(json.loads(row["body"]))
                if len(output) == limit:
                    break
        return output

    def counts(self):
        result = Counter()
        for receipt in self.receipts:
            if receipt["batch_id"] in self.batches:
                result[receipt["category"]] += receipt["activated_count"]
        return dict(result)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--db", type=Path)
    parser.add_argument("--source", required=True, help="Extractor module:function")
    parser.add_argument("--category", choices=PREFIXES, required=True)
    parser.add_argument("--batch", required=True)
    parser.add_argument("--limit", type=int, default=50_000)
    options = parser.parse_args()
    if not 1 <= options.limit <= 50_000:
        raise ValueError("batch capacity is 1..50,000 records")
    root = options.root.resolve()
    import sys
    deps = root / "build/nlp-foundation-01/validation-deps"
    if deps.exists():
        sys.path.insert(0, str(deps))
    from jsonschema_rs import Draft202012Validator

    sys.path.insert(0, str(MODULE))
    package, _, function = options.source.partition(":")
    rows = getattr(import_module(package), function)(root)
    validators = [Draft202012Validator(read(SCHEMA / f"{name}.schema.json"))
                  for name in ("semantic_knowledge_record", "production_batch")]
    destination = options.db or root / BUILD / "private/release.sqlite"
    with closing(connect(destination, read_only=False)) as db:
        prior = digest(batch_receipt(db))
        detail = activate(db, (row for row in rows if CATEGORIES.get(row["kind"]) == options.category),
                          options.batch, options.category, options.limit, *validators, InputProofs(root), prior)
    if detail is None:
        print("No new records eligible for this batch.")


if __name__ == "__main__":
    main()
