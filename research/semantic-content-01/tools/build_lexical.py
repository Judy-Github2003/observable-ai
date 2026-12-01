"""Build an SC01 lexical release from verified local COW and optional OMW IDs.

Codex, 2026-12-01. Only source-grounded records populate the cohort.
"""
from argparse import ArgumentParser
from collections import Counter, defaultdict, deque
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys
import tarfile
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sco.lexical import COW_RELATION, ILI_RELATION, LEXICAL_MATERIALIZER, Lexicon, class_identity, file_sha, typed_category


COW_SHA = "17558fa34235d18892078158dac05c915cf9623510a5e2169f022dc176afbe79"
OMW_SHA = "cf1a799f6283efefeb9006fbf01ad0eb48fb75829f3957362d5741635d5c841e"
UD_SHA = "13213f2fe2d4340c7d45fbd7b77dafeb2748a874b6f71b0fc3743a995c460b95"
COW_RAW = "93e9357dda50a38ce626904c2229479afa177df74d9c504aebfeba06ff2f241e"
OMW_RAW = "0e09dfb7f096bc3f10b9de68ffecf13839fa22ae46fd9b227cec890d204ca1dc"
TYPE_RULE = "OA:SC01:PROOF:COW-NOUN-TYPE:1.0"
ALIGNMENT_TYPE_RULE = "OA:SC01:PROOF:FORWARD-ILI-CROSS-REFERENCE-NOUN-TYPE:1.0"
# Each anchor is the reviewed native synset, independent of any spelling match.
TYPE_ROOTS = {
    "thing": "cow-00001930-n", "person": "cow-00007846-n", "animal": "cow-00015388-n",
    "location": "cow-00027167-n", "organization": "cow-08008335-n", "liquid": "cow-14940100-n",
    "book": "cow-02870092-n", "container": "cow-03094503-n", "fruit": "cow-13134947-n",
    "furniture": "cow-03405725-n",
}
OMW_TYPE_ROOTS = {
    "thing": "omw-en-00001930-n", "person": "omw-en-00007846-n", "animal": "omw-en-00015388-n",
    "location": "omw-en-00027167-n", "organization": "omw-en-08008335-n",
    "liquid": "omw-en-14940100-n", "book": "omw-en-02870092-n", "container": "omw-en-03094503-n",
    "fruit": "omw-en-07705931-n", "furniture": "omw-en-03405725-n",
}
TRAIN_INCLUDE = frozenset({"苹果", "书", "银行", "老师", "医生", "学生", "动物", "海豚", "液体", "椅子", "自行车",
                           "公园", "医院", "博物馆", "工厂", "图书馆", "委员会", "研究所"})
COW_LICENSE = "https://bond-lab.github.io/cow/LICENSE"
OMW_LICENSE = "https://wordnet.princeton.edu/license-and-commercial-use"


SCHEMA = """
PRAGMA page_size=4096;
PRAGMA journal_mode=DELETE;
PRAGMA foreign_keys=ON;
CREATE TABLE lexemes(native_id TEXT PRIMARY KEY, lemma TEXT NOT NULL, forms TEXT NOT NULL);
CREATE TABLE synsets(native_id TEXT PRIMARY KEY, definitions TEXT NOT NULL, examples TEXT NOT NULL, pos TEXT NOT NULL);
CREATE TABLE senses(
    native_id TEXT PRIMARY KEY, entry_id TEXT NOT NULL REFERENCES lexemes, synset_id TEXT NOT NULL REFERENCES synsets,
    pos TEXT NOT NULL, frequency INTEGER NOT NULL, type_proofs TEXT NOT NULL, evidence TEXT NOT NULL, lineage TEXT NOT NULL
);
CREATE TABLE forms(surface TEXT NOT NULL, sense_id TEXT NOT NULL REFERENCES senses, PRIMARY KEY(surface,sense_id));
CREATE TABLE edges(
    edge_id TEXT PRIMARY KEY, namespace TEXT NOT NULL, relation TEXT NOT NULL, from_id TEXT NOT NULL,
    to_id TEXT NOT NULL, evidence TEXT NOT NULL, basis TEXT NOT NULL, UNIQUE(namespace,relation,from_id,to_id)
);
CREATE INDEX edges_outgoing ON edges(from_id,namespace,relation,to_id);
"""


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def verified(path, expected):
    if file_sha(path) != expected:
        raise ValueError(f"source fingerprint mismatch: {path.name}")
    return {"name": path.name, "bytes": path.stat().st_size, "sha256": expected}


def records(path):
    with path.open(encoding="utf-8") as source:
        for row in source:
            yield json.loads(row)


def notice(path, expected, member, out):
    receipt = verified(path, expected)
    with tarfile.open(path, mode="r:xz") as archive:
        entry = archive.getmember(member)
        if not entry.isfile():
            raise ValueError("source rights notice must be a regular file")
        with archive.extractfile(entry) as stream:
            text = stream.read()
    if b"Permission to use, copy, modify and distribute" not in text:
        raise ValueError("source license term changed")
    with out.open("xb") as stream:
        stream.write(text)
    return {**receipt, "rights_notice_sha256": sha256(text).hexdigest(), "rights_notice_member": member}


def frequencies(path):
    counts = Counter()
    if path is None:
        return counts, None
    pin = verified(path, UD_SHA)
    for row in records(path):
        if row["document"].get("split") != "train":
            continue
        for token in row["tokens"]:
            if token.get("node_kind", "word") == "word":
                counts[token["form"]] += 1
    return counts, {**pin, "split": "train", "token_count": sum(counts.values())}


def native_info(row, raw_sha, license_url):
    ref, = row["provenance"]["source_records"]
    item, = row["evidence"]
    if ref["source_file_sha256"] != raw_sha or ref["record_id"] != item["record_id"]:
        raise ValueError("native lineage does not match its pin")
    lineage = {"source_id": ref["source_id"], "version": ref["version"], "record_id": ref["record_id"],
               "source_file_sha256": raw_sha, "license_url": license_url, "rights_status": "LOCAL_ONLY",
               "transformation": LEXICAL_MATERIALIZER}
    return item["evidence_id"], lineage


def covariants(lemma, supplied):
    forms = [lemma]
    for candidate in supplied:
        word = candidate.get("writtenForm") if isinstance(candidate, dict) else candidate
        if isinstance(word, str) and word and word not in forms:
            forms.append(word)
    return forms


def cow(path):
    lexemes, senses, synsets = {}, {}, {}
    kinds = Counter()
    for row in records(path):
        kind, k = row["record_kind"], row["knowledge"]
        kinds[kind] += 1
        if kind not in ("lexical_entry", "lexical_sense", "synset"):
            continue
        evidence, lineage = native_info(row, COW_RAW, COW_LICENSE)
        identity = lineage["record_id"]
        bucket = {"lexical_entry": lexemes, "lexical_sense": senses, "synset": synsets}[kind]
        if identity in bucket:
            raise ValueError("duplicate native identity: " + identity)
        if kind == "lexical_entry":
            bucket[identity] = (k["lemma"], covariants(k["lemma"], k["forms"]), evidence, lineage)
        else:
            bucket[identity] = (k, evidence, lineage)
    return lexemes, senses, synsets, kinds


def relation_edges(nodes, lexical_senses):
    accepted, rejected = {}, Counter()
    for items, expected_targets in ((nodes, nodes), (lexical_senses, lexical_senses)):
        for identity, (item, observation, _source) in items.items():
            for relation in item.get("relations", []):
                target, label = relation.get("target"), relation.get("relType")
                if target not in expected_targets or not label:
                    rejected["missing_target_or_label"] += 1
                    continue
                key = (COW_RELATION, label, identity, target)
                if key in accepted:
                    rejected["duplicate_directed_native_relation"] += 1
                    continue
                accepted[key] = ([observation, expected_targets[target][1]], "SOURCE_NATIVE")
    return accepted, rejected


def explicit_alignments(path, nodes, include_type_support=False):
    cow_ili = defaultdict(list)
    for identity, (record, evidence, _) in nodes.items():
        if (interlingual := record.get("ili")) and interlingual.startswith("i") and interlingual[1:].isdigit():
            cow_ili[interlingual].append((identity, evidence))
    omw_ili = defaultdict(list)
    omw_nouns = {}
    for row in records(path):
        if row["record_kind"] != "synset":
            continue
        k = row["knowledge"]
        linked = k.get("ili") in cow_ili
        if not (linked or include_type_support and k["pos"] == "n"):
            continue
        evidence, _ = native_info(row, OMW_RAW, OMW_LICENSE)
        if linked:
            omw_ili[k["ili"]].append((k["synset_id"], evidence))
        if include_type_support and k["pos"] == "n":
            omw_nouns[k["synset_id"]] = (evidence, [
                (r["target"], r["relType"]) for r in k.get("relations", [])
                if r.get("relType") in {"hypernym", "instance_hypernym"} and r.get("target")
            ])
    result = {}
    for ili in sorted(cow_ili.keys() & omw_ili.keys()):
        if len(cow_ili[ili]) != 1 or len(omw_ili[ili]) != 1:
            continue
        (a, evidence_a), = cow_ili[ili]
        (b, evidence_b), = omw_ili[ili]
        result[ILI_RELATION, "exact_unique_ili_candidate", a, b] = (
            [evidence_a, evidence_b], "EXACT_UNIQUE_ILI_FORWARD_ONLY")
    return result, omw_nouns


def label_edges(edges):
    for key, (evidence, basis) in sorted(edges.items()):
        identity = "OA:SC01:EDGE:" + sha256(canonical(key).encode()).hexdigest()
        yield identity, *key, canonical(evidence), basis


def type_proofs(synsets, relations):
    """Use only named, forward hypernyms to build bounded type-candidate paths."""
    reverse_walk = defaultdict(list)
    for edge_id, _, label, source, target, _evidence, _basis in label_edges(relations):
        if (label in {"hypernym", "instance_hypernym"} and source in synsets and target in synsets
                and synsets[source][0]["pos"] == synsets[target][0]["pos"] == "n"):
            reverse_walk[target].append((source, edge_id))
    proofs = defaultdict(dict)
    missing_roots = []
    for label, anchor in TYPE_ROOTS.items():
        if anchor not in synsets or synsets[anchor][0]["pos"] != "n":
            missing_roots.append(anchor)
            continue
        seen = {anchor}
        queue = deque([(anchor, (), 0)])
        anchor_ref = synsets[anchor][1]
        while queue:
            current, path, depth = queue.popleft()
            proofs[current][label] = [TYPE_RULE, anchor_ref, *path]
            if depth == 12:
                continue
            for child, edge in reverse_walk[current]:
                if child not in seen:
                    seen.add(child)
                    queue.append((child, (edge, *path), depth + 1))
    return proofs, missing_roots


def projected_type_candidates(cow_nodes, omw_nouns, alignments, proofs):
    """A COW noun may use an OMW ancestor only through an admitted forward cross-reference."""
    supported = defaultdict(dict)
    reverse_walk = defaultdict(list)
    for child, (evidence, parents) in omw_nouns.items():
        for parent, label in parents:
            if parent not in omw_nouns:
                continue
            identity = "OA:SC01:SUPPORT:OMW-HIERARCHY:" + sha256(canonical([label, child, parent]).encode()).hexdigest()
            reverse_walk[parent].append((child, (identity, evidence)))
    for label, anchor in OMW_TYPE_ROOTS.items():
        if anchor not in omw_nouns:
            raise ValueError("reviewed OMW root not present at the verified version: " + anchor)
        seen = {anchor}
        queue = deque([(anchor, (), 0)])
        while queue:
            current, path, depth = queue.popleft()
            supported[current][label] = [omw_nouns[anchor][0], *path]
            if depth == 16:
                continue
            for child, edge in reverse_walk[current]:
                if child not in seen:
                    seen.add(child)
                    queue.append((child, (*edge, *path), depth + 1))
    activated = Counter()
    for edge_id, _, _label, from_id, to_id, serialized, basis in label_edges(alignments):
        if basis != "EXACT_UNIQUE_ILI_FORWARD_ONLY" or from_id not in cow_nodes or cow_nodes[from_id][0]["pos"] != "n":
            continue
        if to_id not in supported:
            continue
        mapped = proofs[from_id]
        for label, path in supported[to_id].items():
            if label not in mapped:
                mapped[label] = list(dict.fromkeys([ALIGNMENT_TYPE_RULE, edge_id, *json.loads(serialized), *path]))
                activated[label] += 1
    return activated


def populate(db, lexemes, senses, synsets, edges, proofs, freq, limit):
    skipped = Counter()
    eligible = []
    for identity, (record, evidence, lineage) in senses.items():
        entry, synset = record["lexical_entry_id"], record["synset_id"]
        if entry not in lexemes or synset not in synsets:
            skipped["broken_native_endpoint"] += 1
            continue
        lemma, forms, entry_evidence, entry_lineage = lexemes[entry]
        if not lemma or not any("\u3400" <= char <= "\u9fff" or "\U00020000" <= char <= "\U000323af"
                                for word in forms for char in word):
            skipped["no_cjk_form"] += 1
            continue
        concept_evidence, concept_lineage = synsets[synset][1:]
        frequency = max(freq[word] for word in forms)
        concepts = proofs.get(synset, {})
        rank = (-int(lemma in TRAIN_INCLUDE), -frequency, identity)
        eligible.append((rank, identity, entry, synset, record["pos"], frequency, concepts,
                         canonical([evidence, entry_evidence, concept_evidence]),
                         canonical([lineage, entry_lineage, concept_lineage])))
    selected = sorted(eligible)[:limit]
    active_lexemes = sorted({row[2] for row in selected})
    db.executescript(SCHEMA)
    db.executemany("INSERT INTO lexemes VALUES(?,?,?)",
                   ((key, lexemes[key][0], canonical(lexemes[key][1])) for key in active_lexemes))
    db.executemany("INSERT INTO synsets VALUES(?,?,?,?)",
                   ((key, canonical([x["text"] for x in row[0]["definitions"] if x.get("text")]),
                     canonical([{"origin": "SOURCE_NATIVE", "text": x["text"]} for x in row[0]["examples"]
                                if x.get("text")]), row[0]["pos"]) for key, row in sorted(synsets.items())))
    db.executemany("INSERT INTO senses VALUES(?,?,?,?,?,?,?,?)",
                   ((identity, entry, synset, pos, frequency, canonical(types), evidence, lineage)
                    for _, identity, entry, synset, pos, frequency, types, evidence, lineage in selected))
    db.executemany("INSERT INTO forms VALUES(?,?)",
                   ((form, identity) for _rank, identity, entry, *_ in selected for form in lexemes[entry][1]))
    db.executemany("INSERT INTO edges VALUES(?,?,?,?,?,?,?)", label_edges(edges))
    db.commit()
    if db.execute("PRAGMA integrity_check").fetchone() != ("ok",) or db.execute("PRAGMA foreign_key_check").fetchall():
        raise RuntimeError("lexical build failed integrity checks")
    return {
        "eligible_source_senses": len(eligible), "active_source_sense_classes": len(selected),
        "unique_spellings": db.execute("SELECT count(DISTINCT surface) FROM forms").fetchone()[0],
        "ambiguous_spellings": db.execute("""SELECT count(*) FROM
            (SELECT surface FROM forms GROUP BY surface HAVING count(*)>1)""").fetchone()[0],
        "active_lexeme_records": len(active_lexemes), "native_synset_records": len(synsets),
        "inherited_nominal_candidate_types": dict(Counter(typed_category(row[6]) for row in selected
                                                          if row[4] == "n" and typed_category(row[6]))),
        "source_pos_counts": dict(Counter(row[4] for row in selected)),
        "excluded_senses": dict(skipped), "longest_form": db.execute("SELECT max(length(surface)) FROM forms").fetchone()[0],
        "positive_corpus_frequency_classes": sum(row[5] > 0 for row in selected),
        "first_native_ids": [row[1] for row in selected[:5]],
    }


def build_staging(args):
    args.out.mkdir(parents=True, exist_ok=False)
    inputs = {"cow_normalized": verified(args.cow, COW_SHA),
              "cow_archive": notice(args.cow_raw, COW_RAW, "cow/LICENSE", args.out / "COW_LICENSE.txt")}
    freq, ud_receipt = frequencies(args.ud_train)
    if ud_receipt is not None:
        inputs["frequency_source"] = ud_receipt
    lexemes, sense_rows, synsets, source_kinds = cow(args.cow)
    edges, rejected = relation_edges(synsets, sense_rows)
    proofs, missing_roots = type_proofs(synsets, edges)
    projected_counts = {}
    if args.omw is not None:
        inputs["omw_normalized"] = verified(args.omw, OMW_SHA)
        inputs["omw_archive"] = notice(args.omw_raw, OMW_RAW, "omw-en/LICENSE", args.out / "OMW_LICENSE.txt")
        alignments, omw_nouns = explicit_alignments(args.omw, synsets, args.ili_type_candidates)
        edges.update(alignments)
        if args.ili_type_candidates:
            projected_counts = dict(projected_type_candidates(synsets, omw_nouns, alignments, proofs))
    database = args.out / "lexicon.sqlite"
    with sqlite3.connect(database) as db:
        info = populate(db, lexemes, sense_rows, synsets, edges, proofs, freq, args.limit)
    db.close()
    digest = file_sha(database)
    manifest = {"batch_id": args.batch, "materializer": LEXICAL_MATERIALIZER, "database_sha256": digest,
                "database_bytes": database.stat().st_size, "source_inputs": inputs, "source_counts": dict(source_kinds),
                "cohort_id": "OA:SC01:LEXICON:" + digest, "release_scope": "LOCAL_ONLY", "statistics": info,
                "longest_form": info["longest_form"], "relation_namespaces": dict(Counter(key[0] for key in edges)),
                "rejected_relation_counts": dict(rejected), "missing_curated_type_anchors": missing_roots}
    if args.ili_type_candidates:
        manifest["forward_ili_type_candidates"] = {"by_type": projected_counts, "maximum_hypernym_depth": 16,
                                                   "authority": "CHART_CANDIDATE_ONLY", "rule_id": ALIGNMENT_TYPE_RULE,
                                                   "verified_world_facts_or_roles": 0}
    (args.out / "manifest.json").write_text(canonical(manifest) + "\n", encoding="utf-8", newline="\n")
    with Lexicon.open(args.out, digest) as lexicon:
        loaded = [lexicon.by_id(class_identity(identity)) for identity in info["first_native_ids"]]
        if len(set(item.CLASS_ID for item in loaded)) != len(loaded):
            raise ValueError("actual student Class identities collide")
        proof = {"materialized_distinct_classes": len(set(loaded)),
                 "class_ids": [cls.CLASS_ID for cls in loaded],
                 "class_subtypes": [cls.__name__ for cls in loaded],
                 "has_class_owned_evidence": all(cls.evidence_ids() for cls in loaded),
                 "student_lookup": {form: lexicon.lookup(form)["status"]
                                    for form in ("苹果", "银行", "无此源词語暫證")}}
    manifest["initial_runtime_call_receipt"] = proof
    (args.out / "manifest.json").write_text(canonical(manifest) + "\n", encoding="utf-8", newline="\n")
    return manifest


def build(args):
    target = args.out.resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        raise FileExistsError(target)
    # Publish the complete cohort only after the integrity and Class checks.
    with TemporaryDirectory(prefix="sc01-lexical-", dir=target.parent) as temporary:
        args.out = Path(temporary) / "cohort"
        manifest = build_staging(args)
        args.out.rename(target)
    print(canonical(manifest))


def parse_args():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--cow", type=Path, required=True)
    parser.add_argument("--cow-raw", type=Path, required=True)
    parser.add_argument("--omw", type=Path)
    parser.add_argument("--omw-raw", type=Path)
    parser.add_argument("--ud-train", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--batch", required=True)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--ili-type-candidates", action="store_true")
    args = parser.parse_args()
    if (args.omw is None) != (args.omw_raw is None) or (args.limit is not None and args.limit < 1):
        parser.error("Provide both OMW paths, if used, and a positive limit")
    if args.ili_type_candidates and args.omw is None:
        parser.error("ILI type candidates require SHA-verified COW and OMW")
    return args


if __name__ == "__main__":
    build(parse_args())
