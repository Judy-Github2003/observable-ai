"""Stratified lexical and relation verification against the already pinned native sources.

Codex, 2026-12-02. Only aggregate verification evidence is written.
"""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from contextlib import closing
from csv import DictReader, QUOTE_NONE
from io import TextIOWrapper
import json
from pathlib import Path
import sqlite3
import sys
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sources_lexical as source
from sources_lexical_extra import CLD, CLD_MEMBER, writing_profile


KIND_GROUPS = (
    (source.HOWNET, "LEXICAL_SENSE_CLASS"),
    (source.HOWNET, "SEMEME_RELATION"),
    (source.MICLS, "WSD_CONTEXT_OBSERVATION"),
    ("THUOCL", "DOMAIN_MEMBERSHIP"),
    ("TONGJIAZI-CCL2023", "DIRECTED_LEXICAL_RELATION"),
    (CLD, "LEXICAL_ATTRIBUTE"),
)


def active_sample(database, sample_size):
    selected = {}
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True, timeout=45)) as connection:
        connection.execute("BEGIN")
        for resource, kind in KIND_GROUPS:
            query = """
                SELECT knowledge.body FROM knowledge JOIN batch ON knowledge.batch_id=batch.id
                WHERE knowledge.source=? AND knowledge.kind=? AND batch.total>0
                ORDER BY knowledge.id LIMIT ?
            """
            selected[resource, kind] = [json.loads(body) for body, in connection.execute(query, (resource, kind, sample_size))]
    return selected


def native_hownet(root, items, arcs):
    expected = {r["source_lineage"][0]["native_record_id"] for r in items}
    expected.update(r["semantic_payload"]["endpoint_evidence"]["from"]["native_sense_id"]
                    for r in arcs if r["semantic_payload"]["relation"].startswith("KDML:"))
    senses, taxonomy, catalogue = {}, set(), set()
    for typ, body, prov in source._normalized(root, source.HOWNET, source.HOWNET_NORMALIZED):
        if typ == "sememe":
            catalogue.add(body["sememe_id"])
        if typ == "sememe_relation":
            taxonomy.add((body["source"], body["source_relation"], body["target"]))
        if typ == "sememe_sense" and body["sense_id"] in expected:
            senses[body["sense_id"]] = (body, prov)
    return senses, taxonomy, catalogue


def check_sense(record, native):
    claim = record["semantic_payload"]
    known = native.get(claim["native_sense_id"])
    if not known:
        return False
    observed, attribution = known
    return (claim["definition_tree"] == observed["definition_tree"]
            and claim["definition"] == observed["definition"]
            and claim["form"] == source._form(observed["forms"]["zh"])
            and claim["pos"] == source._form(observed["pos"]["zh"])
            and record["source_lineage"][0]["native_record_id"] == attribution["record_id"]
            and record["source_lineage"][0]["source_file_sha256"] == attribution["source_file_sha256"])


def walk_to(tree, path):
    branch = tree[path[0]]
    for depth, position in enumerate(path[1:], 1):
        node = branch[position]
        if depth == len(path) - 1:
            return node
        branch = node["children"]
    raise ValueError("a path must identify one node")


def check_sememe(record, native, taxonomy, catalogue):
    claim = record["semantic_payload"]
    edge = (claim["from_id"], claim["relation"], claim["to_id"])
    if not claim["relation"].startswith("KDML:"):
        return edge in taxonomy and claim["from_id"] in catalogue and claim["to_id"] in catalogue
    ends = claim["endpoint_evidence"]
    parent = ends["from"]
    child = ends["to"]
    if child["path"][:-1] != parent["path"] or len(record["dependencies"]) != 1:
        return False
    tree = native[parent["native_sense_id"]][0]["definition_tree"]
    p = walk_to(tree, parent["path"])
    c = walk_to(tree, child["path"])
    return (p["name"] == parent["head_sememe"] in catalogue
            and c["name"] == child["native_sememe_id"] == claim["to_id"] in catalogue
            and "KDML:" + c["role"] == claim["relation"])


def verify_micls(root, records):
    directory = root / source.SR02 / "private/downloads/MICLS"
    parsed = defaultdict(set)
    wanted = {(r["semantic_payload"]["form"], r["semantic_payload"]["context"]) for r in records}
    train = directory / "train.tsv"
    pin = source._known_file(root, train)
    with train.open(encoding="utf-8-sig", newline="") as stream:
        for row in DictReader(stream, delimiter="\t", quoting=QUOTE_NONE):
            candidate = source._form(row["word"]), source._form(row["context"])
            if candidate in wanted and row["label"] in ("0", "1"):
                parsed[candidate].add((source._form(row["definition"]), row["label"] == "1"))
    heldout = set()
    for name in ("val", "test"):
        test = directory / (name + ".tsv")
        source._known_file(root, test)
        with test.open(encoding="utf-8-sig", newline="") as stream:
            for row in DictReader(stream, delimiter="\t", quoting=QUOTE_NONE):
                heldout.add(source._context_fold(source._form(row["context"])))
    results = []
    for r in records:
        claim = r["semantic_payload"]
        key = claim["form"], claim["context"]
        proposals = {(row["definition"], row["licensed_match"]) for row in claim["candidate_definitions"]}
        spans = {i for i in range(len(key[1])) if key[1].startswith(key[0], i)}
        results.append(proposals == parsed[key] and any(label for _, label in proposals)
                       and source._context_fold(key[1]) not in heldout
                       and claim["target_spans"] == [[i, i+len(key[0])] for i in sorted(spans)]
                       and r["source_lineage"][0]["source_file_sha256"] == pin)
    return results


def verify_thuocl(root, records):
    path = root / source.SR02 / "private/downloads/THUOCL/THUOCL.zip"
    source._known_file(root, path)
    members = defaultdict(dict)
    for r in records:
        claim = r["semantic_payload"]
        at = claim["source_locator"]
        members[at["member"]][at["line"]] = claim["endpoint_evidence"]["from"]["form"]
    results = []
    with ZipFile(path) as archive:
        for name, expected in members.items():
            with archive.open(name) as raw, TextIOWrapper(raw, encoding="utf-8-sig") as stream:
                found = {i: source._form(line.split("\t")[0]) for i, line in enumerate(stream, 1) if i in expected}
            results.extend(found.get(i) == form for i, form in expected.items())
    return results


def verify_tongjiazi(root, records):
    folder = root / source.SR02 / "private/downloads/TONGJIAZI-CCL2023"
    native = {}
    for filename, identity, start, end in (
        ("tongjia_links.jsonl", "通假字关系ID", "通假字", "正字"),
        ("xingsheng_links.jsonl", "形声关系ID", "形声字", "声旁"),
    ):
        path = next(folder.rglob(filename))
        source._known_file(root, path)
        native[filename] = {r[identity]: (r[start], r[end]) for r in source._json_lines(path)}
    results = []
    for row in records:
        claim = row["semantic_payload"]
        loc = claim["source_locator"]
        pair = tuple(claim["endpoint_evidence"][key]["form"] for key in ("from", "to"))
        results.append(bool(loc["witnesses"]) and
                       all(native[loc["member"]][w["native_relation_id"]] == pair for w in loc["witnesses"]))
    return results


def verify_cld(root, records):
    path = root / source.SR02 / "private/downloads/CLD-2.1/CLD2.1.csv.zip"
    pin = source._known_file(root, path)
    expected = {r["semantic_payload"]["source_locator"]["csv_record"]: r for r in records}
    results = []
    with ZipFile(path) as archive, archive.open(CLD_MEMBER) as raw, TextIOWrapper(
            raw, encoding="utf-8-sig", newline="") as stream:
        for index, row in enumerate(DictReader(stream), 2):
            record = expected.pop(index, None)
            if record is None:
                continue
            claim = record["semantic_payload"]
            slots = claim["aligned_character_slots"]
            profile = writing_profile(row)
            results.append(profile == {k: v for k, v in claim.items() if k != "source_locator"}
                           and record["source_lineage"][0]["source_file_sha256"] == pin
                           and "".join(x["written_character"] for x in slots) == row["Word"]
                           and all(row[f"C{i}Type"] == slot["native_construction_code"]
                                   and row[f"C{i}Tone"] == str(slot["in_word_tone"])
                                   for i, slot in enumerate(slots, 1)))
    return results + [False] * len(expected)


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, required=True)
    cli.add_argument("--db", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--per-stratum", type=int, default=800)
    cli.add_argument("--alias-ledger", type=Path, help="write the local-only HowNet assertion alias ledger")
    args = cli.parse_args()
    root = args.root.resolve()
    release_records = active_sample(args.db, args.per_stratum)
    senses = release_records[source.HOWNET, "LEXICAL_SENSE_CLASS"]
    edges = release_records[source.HOWNET, "SEMEME_RELATION"]
    counts = {}
    reports = []
    if senses or edges:
        native, taxonomy, catalogue = native_hownet(root, senses, edges)
        reports.append(("HowNet sense vs native KDML", [check_sense(r, native) for r in senses]))
        reports.append(("HowNet relation vs native taxonomy/role path",
                        [check_sememe(r, native, taxonomy, catalogue) for r in edges]))
    for label, key, verify in (
        ("MiCLS context/labels vs train and reserved split", (source.MICLS, "WSD_CONTEXT_OBSERVATION"), verify_micls),
        ("THUOCL term/domain vs original archive member", ("THUOCL", "DOMAIN_MEMBERSHIP"), verify_thuocl),
        ("Tongjiazi endpoints vs original directional graph", ("TONGJIAZI-CCL2023", "DIRECTED_LEXICAL_RELATION"),
         verify_tongjiazi),
        ("CLD word positions and character types vs original table", (CLD, "LEXICAL_ATTRIBUTE"), verify_cld),
    ):
        rows = release_records[key]
        if rows:
            reports.append((label, verify(root, rows)))
    checked = Counter()
    for label, results in reports:
        counts[label] = {"actual": len(results), "pass": sum(results), "failed": len(results) - sum(results)}
        checked.update(counts[label])
    alias_receipt = None
    if args.alias_ledger:
        alias_count = 0
        with args.alias_ledger.open("x", encoding="utf-8", newline="\n") as ledger:
            def record_alias(alias, canonical, semantic_hash, historical):
                nonlocal alias_count
                row = {"alias_native_id": alias, "canonical_native_id": canonical,
                       "assertion_sha256": semantic_hash, "historical": historical,
                       "equivalence_scope": "Chinese form, POS and exact typed KDML assertion"}
                ledger.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
                alias_count += 1

            distinct = sum(1 for _ in source.hownet_senses(root, record_alias))
        alias_receipt = {"alias_native_ids": alias_count, "new_unique": distinct,
                         "ledger_sha256": source._file_sha(args.alias_ledger),
                         "disposition": "local_only; source identities retained"}
    with args.out.open("x", encoding="utf-8", newline="\n") as report:
        json.dump({"sampling": "first hashes ordered by stable record ID per resource and semantic type",
                   "counts": counts, "totals": checked, "semantic_alias_ledger": alias_receipt,
                   "inputs": "local source bytes, hash pins, no external service"}, report, ensure_ascii=False, indent=2)
        report.write("\n")
    print(json.dumps(checked))
    if checked["failed"] or not checked["actual"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
