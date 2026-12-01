"""Typed COW lexical Classes in a pinned, read-only research cohort.

Codex, 2026-12-01. Source records and relation evidence stay local.
"""
from collections import Counter
from hashlib import file_digest
import json
from pathlib import Path
import sqlite3
from weakref import WeakValueDictionary


SOURCE_ID = "COW-1.1"
VERSION = "1.1"
CLASS_PREFIX = "OA:SC01:CLASS:COW-1.1:"
SOURCE_PROFILE = "cmn-Hans"
COW_RELATION = "COW-1.1:WN-LMF"
ILI_RELATION = "SC01:COW-1.1→OMW-EN-2.0:ILI"
LEXICAL_MATERIALIZER = "sc01-lexical/1.0"
NOUN_CATEGORIES = {
    "person": "person", "organization": "organization", "location": "location",
    "thing": "thing", "animal": "thing", "liquid": "thing", "book": "thing",
    "container": "thing", "fruit": "thing", "furniture": "thing",
}
TYPE_PRIORITIES = {"thing": 1, "person": 2, "organization": 2, "location": 2, "animal": 3,
                   "liquid": 3, "book": 3, "container": 3, "fruit": 3, "furniture": 3}


def file_sha(path):
    with Path(path).open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def class_identity(native_id):
    return CLASS_PREFIX + native_id


def typed_category(proofs):
    """Return one defensible candidate type or abstain on conflicting roots."""
    supported = [value for value in proofs if value in NOUN_CATEGORIES]
    if len({NOUN_CATEGORIES[value] for value in supported if value != "thing"}) > 1:
        return None
    best = sorted(supported, key=lambda value: (-TYPE_PRIORITIES[value], value))
    if len(best) >= 2 and TYPE_PRIORITIES[best[0]] == TYPE_PRIORITIES[best[1]]:
        return None
    return best[0] if best else None


class LexicalSense:
    """Shared methods operate on the data and identity owned by a concrete sense subclass."""

    @classmethod
    def evidence_ids(cls):
        return tuple(dict.fromkeys([*cls.SOURCE_EVIDENCE, *(step for path in cls.TYPE_PROOFS.values() for step in path)]))

    @classmethod
    def analyze(cls, span, surface):
        if surface not in cls.FORMS or span[1] - span[0] != len(surface):
            raise ValueError("lexical surface or exact span does not match its sense Class")
        if cls.POS != "n":
            return None
        label = typed_category(cls.TYPE_PROOFS)
        if label is None:
            return None
        entity_type = NOUN_CATEGORIES[label]
        return {"kind": "nominal", "head": surface, "id": surface, "entity_type": entity_type,
                "entity_class": label, "span": list(span), "sense_id": cls.CLASS_ID,
                "source_sense_id": cls.NATIVE_ID, "source_synset_id": cls.SYNSET_ID,
                "modifiers": [], "quantity": None, "classifier": None,
                "type_evidence": list(cls.TYPE_PROOFS[label]), "evidence_ids": list(cls.evidence_ids())}

    @classmethod
    def describe(cls):
        return {
            "class_id": cls.CLASS_ID, "class_kind": "LEXICAL_SENSE", "version": VERSION,
            "language_profile": SOURCE_PROFILE, "canonical_form": cls.LEMMA,
            "variants": list(cls.FORMS[1:]), "pos": cls.POS, "definition": cls.DEFINITION,
            "source_identity": {"source_id": SOURCE_ID, "version": VERSION, "sense_id": cls.NATIVE_ID,
                                "lexical_entry_id": cls.ENTRY_ID, "synset_id": cls.SYNSET_ID},
            "source_lineage": [dict(entry) for entry in cls.LINEAGE],
            "status": "ACTIVE", "content_origin": "SOURCE_NORMALIZED",
            "semantic_types": list(cls.TYPE_PROOFS), "license_refs": ["https://bond-lab.github.io/cow/LICENSE"],
            "redistribution": "LOCAL_ONLY", "examples": [dict(example) for example in cls.EXAMPLES],
            "evidence_ids": list(cls.evidence_ids()), "ambiguity_group": f"{SOURCE_ID}:{cls.LEMMA}",
        }

    @classmethod
    def relation_edges(cls, cohort, namespace=COW_RELATION):
        """Scope relations to the owning lexical sense or concept."""
        return (*cohort.relation_edges(cls.NATIVE_ID, namespace), *cohort.relation_edges(cls.SYNSET_ID, namespace))


class Lexicon:
    def __init__(self, connection, manifest):
        self.db = connection
        self.manifest = manifest
        self._classes = WeakValueDictionary()
        self._forms = {}
        self.last_lattice = {}

    @classmethod
    def open(cls, release_dir, expected_sha=None):
        root = Path(release_dir).resolve()
        manifest = json.loads((root / "manifest.json").read_bytes())
        database = root / "lexicon.sqlite"
        digest = file_sha(database)
        if (manifest["materializer"] != LEXICAL_MATERIALIZER or manifest["database_sha256"] != digest
                or (expected_sha is not None and digest != expected_sha)):
            raise ValueError("lexical database does not match the pinned release")
        connection = sqlite3.connect(database.as_uri() + "?mode=ro&immutable=1", uri=True)
        connection.row_factory = sqlite3.Row
        return cls(connection, manifest)

    @property
    def cohort_id(self):
        return self.manifest["cohort_id"]

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.db.close()

    def by_id(self, class_id):
        if not class_id.startswith(CLASS_PREFIX):
            return None
        if class_id not in self._classes:
            row = self.db.execute("""
                SELECT s.*, w.forms, w.lemma, c.definitions, c.examples
                FROM senses s JOIN lexemes w ON s.entry_id=w.native_id
                     JOIN synsets c ON s.synset_id=c.native_id
                WHERE s.native_id=?
                """, (class_id.removeprefix(CLASS_PREFIX),)).fetchone()
            if row is None:
                return None
            values = {
                "CLASS_ID": class_id, "NATIVE_ID": row["native_id"], "ENTRY_ID": row["entry_id"],
                "SYNSET_ID": row["synset_id"], "POS": row["pos"], "LEMMA": row["lemma"],
                "FORMS": tuple(json.loads(row["forms"])), "TYPE_PROOFS": json.loads(row["type_proofs"]),
                "DEFINITION": next(iter(json.loads(row["definitions"])), None),
                "EXAMPLES": tuple(json.loads(row["examples"])),
                "SOURCE_EVIDENCE": tuple(json.loads(row["evidence"])),
                "LINEAGE": tuple(json.loads(row["lineage"])),
            }
            # The Class identity is stable by source sense and distinct across homographs.
            name = "CowSense_" + row["native_id"].replace("-", "_")
            self._classes[class_id] = type(name, (LexicalSense,), values)
        return self._classes[class_id]

    def candidates(self, surface, pos=None, entity_type=None):
        if surface not in self._forms:
            self._forms[surface] = tuple(row["sense_id"] for row in self.db.execute("""
                SELECT v.sense_id FROM forms v JOIN senses s ON s.native_id=v.sense_id
                WHERE v.surface=? ORDER BY s.frequency DESC, s.native_id
                """, (surface,)))
        classes = [self.by_id(class_identity(native_id)) for native_id in self._forms[surface]]
        return tuple(candidate for candidate in classes
                     if (pos is None or candidate.POS == pos)
                     and (entity_type is None
                          or NOUN_CATEGORIES.get(typed_category(candidate.TYPE_PROOFS)) == entity_type))

    def lookup(self, surface, pos=None, entity_type=None):
        candidates = self.candidates(surface, pos, entity_type)
        status = "UNKNOWN" if not candidates else "RESOLVED" if len(candidates) == 1 else "AMBIGUOUS"
        return {"status": status, "candidates": [candidate.describe() for candidate in candidates],
                "selected_class_id": candidates[0].CLASS_ID if status == "RESOLVED" else None,
                "filters": {"pos": pos, "entity_type": entity_type},
                "cohort_id": self.cohort_id, "model_calls": 0}

    def relation_edges(self, from_id, namespace=COW_RELATION, relation=None):
        rows = self.db.execute("""
            SELECT * FROM edges WHERE from_id=? AND namespace=?
            AND (? IS NULL OR relation=?) ORDER BY relation,to_id
            """, (from_id, namespace, relation, relation))
        return tuple({"id": row["edge_id"], "namespace": row["namespace"], "relation": row["relation"],
                      "from_id": row["from_id"], "to_id": row["to_id"], "direction": "FORWARD",
                      "evidence_ids": json.loads(row["evidence"]), "basis": row["basis"]} for row in rows)

    def align_ili(self, from_id, to_id):
        provided = self.relation_edges(from_id, ILI_RELATION)
        direct = next((edge for edge in provided if edge["to_id"] == to_id), None)
        if direct is not None:
            return {"status": "RESOLVED", "edge": direct}
        observed_reverse = any(edge["to_id"] == from_id for edge in self.relation_edges(to_id, ILI_RELATION))
        return {"status": "QUARANTINED" if observed_reverse else "UNKNOWN", "edge": None}

    def native_asset(self, em01_module, identity=None):
        """Declare the lexical cohort as a pinned, read-only EM01 capability."""
        lexicon = self
        asset_id = self.cohort_id if identity is None else identity
        pins = tuple(row["sha256"] for row in self.manifest["source_inputs"].values())
        code = file_sha(Path(__file__))

        class LexicalCohort(em01_module.Asset):
            ID = asset_id
            KIND = "SC01_SOURCE_LEXICAL_COHORT"
            SOURCES = pins

            @classmethod
            def fingerprint(cls):
                return em01_module.digest([cls.ID, lexicon.manifest["database_sha256"], pins, code])

            @classmethod
            def lookup(cls, context, surface, pos=None, entity_type=None):
                value = lexicon.lookup(surface, pos=pos, entity_type=entity_type)
                context.record("lexical_classes_considered", choices=[row["class_id"] for row in value["candidates"]],
                               selected=value["selected_class_id"], scope=value["filters"])
                return value

            @classmethod
            def by_class_id(cls, context, class_id):
                sense = lexicon.by_id(class_id)
                context.record("lexical_class_loaded", class_id=class_id,
                               loaded=sense is not None, evidence_ids=sense.evidence_ids() if sense else ())
                return {"status": "RESOLVED", "record": sense.describe()} if sense else {"status": "UNKNOWN", "record": None}

            @classmethod
            def directed_ili(cls, context, from_id, to_id):
                value = lexicon.align_ili(from_id, to_id)
                context.record("direction_checked", from_id=from_id, to_id=to_id, status=value["status"])
                return value

        return LexicalCohort

    def lattice(self, text, chart, blocked=(), include_untyped=False):
        """Supply bounded GE03 competitors. Untyped nouns do not satisfy SF01 valency."""
        excluded = frozenset(blocked)
        bound = self.manifest["longest_form"]
        counts = Counter()
        offered = []
        for start in range(len(text)):
            for end in range(start + 1, min(len(text), start + bound) + 1):
                surface = text[start:end]
                if surface in excluded or (start, end) in excluded:
                    continue
                for candidate in self.candidates(surface, pos="n"):
                    counts["noun_candidates"] += 1
                    value = candidate.analyze((start, end), surface)
                    if value is None:
                        counts["untyped_or_conflicting"] += 1
                        if not include_untyped:
                            continue
                        value = {"kind": "nominal", "head": surface, "id": surface, "span": [start, end],
                                 "entity_type": "unknown", "entity_class": "unknown",
                                 "sense_id": candidate.CLASS_ID, "source_sense_id": candidate.NATIVE_ID,
                                 "source_synset_id": candidate.SYNSET_ID, "modifiers": [], "quantity": None,
                                 "classifier": None, "evidence_ids": list(candidate.evidence_ids())}
                    offered.append(chart.Edge(start, end, "NP", chart.Value("NP", value),
                                              lexeme_id="OA:SC01:LEXEME:COW-1.1:" + candidate.ENTRY_ID,
                                              sense_id=candidate.CLASS_ID,
                                              features=(("entity_type", value["entity_type"]),)))
                    counts["offered"] += 1
        self.last_lattice = dict(counts)
        return tuple(offered)
