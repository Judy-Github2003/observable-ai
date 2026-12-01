"""Reproducible confidential cohorts from pinned local NLP-IR. Codex, 2026-12-01."""

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re

SEED = "ObservableAI-NLP-KNOWLEDGE-01-2026-12-01-v1"
COW, HOW, OMW = "COW-1.1", "HOWNET-OPEN", "OMW-EN-2.0"
SPLITS = ("TRAIN", "DEV", "HELDOUT")
VERSION = "nlpk-cohort/1.0"
COW_QUOTAS = {"TRAIN": 42, "DEV": 14, "HELDOUT": 14}
HOW_QUOTAS = {"TRAIN": 120, "DEV": 40, "HELDOUT": 40}
CJK = re.compile(r"[\u3400-\u9fff\U00020000-\U000323af]")
ILI = re.compile(r"i[0-9]+")
KINDS = {
    COW: {"lexical_entry", "lexical_sense", "synset"},
    HOW: {"sememe_sense", "sememe", "sememe_relation"},
    OMW: {"synset"},
}


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_json(path):
    return json.loads(path.read_bytes())


def write_json(path, data):
    path.write_bytes(canonical(data) + b"\n")


def native_id(row):
    return row["provenance"]["source_records"][0]["record_id"]


def fingerprint(*parts):
    return sha(canonical(parts))


def score(*parts):
    return fingerprint(SEED, *parts)


def hashed_split(family_id):
    bucket = int(score("split", family_id)[:12], 16) % 100
    return SPLITS[(bucket >= 60) + (bucket >= 80)]


def tree_nodes(tree):
    def visit(node):
        yield node
        for child in node["children"]:
            yield from visit(child)
    for group in tree:
        for root in group:
            yield from visit(root)


def tree_features(tree):
    nodes = list(tree_nodes(tree))
    return any(node["children"] and any(child["role"] for child in node["children"])
               for node in nodes)


def cow_forms(entry):
    forms = [entry["lemma"], *(f.get("writtenForm") for f in entry["forms"])]
    return sorted({f for f in forms if isinstance(f, str) and CJK.search(f)})


def source_locks(normalized, resource_manifest):
    conversion = read_json(normalized / "conversion_manifest.json")
    resource = read_json(resource_manifest)
    resource_hash = sha(resource_manifest.read_bytes())
    if resource_hash != conversion["resource_manifest_sha256"]:
        raise ValueError("resource manifest differs from locked conversion")
    resources = {row["source_id"]: row for row in resource}
    locked = {row["source_id"]: row["output"] for row in conversion["sources"]
              if row["source_id"] in KINDS}
    if locked.keys() != KINDS.keys() or conversion["ir_version"] != "0.2.0":
        raise ValueError("missing source or unexpected IR version")
    return resources, locked, {
        "resource_manifest_sha256": resource_hash,
        "conversion_manifest_sha256": sha((normalized / "conversion_manifest.json").read_bytes()),
        "converter_commit": conversion["converter_commit"],
        "ir_version": conversion["ir_version"],
        "sources": {sid: {
            "version": resources[sid]["version"], "archive_sha256": resources[sid]["archive_sha256"],
            "normalized": locked[sid], "license_ref": resources[sid]["rights"]["data_license"],
            "source_url": resources[sid]["source_url"],
        } for sid in KINDS},
    }


def field_view(source, kind, k):
    if source == HOW and kind == "sememe_sense":
        return {"form": k.get("forms", {}).get("zh"), "pos": k.get("pos", {}).get("zh"),
                "nested": tree_features(k.get("definition_tree") or [])}
    if source == OMW:
        return {"ili": k.get("ili"), "id": k["synset_id"]}
    return k


def index_corpora(normalized, locked):
    index, counts = {}, {}
    for source, accepted_kinds in KINDS.items():
        path = normalized / locked[source]["path"]
        if path.stat().st_size != locked[source]["bytes"]:
            raise ValueError(f"size mismatch: {path}")
        digest = hashlib.sha256()
        offset = 0
        filtered = defaultdict(dict)
        seen = Counter()
        with path.open("rb") as stream:
            for line in stream:
                digest.update(line)
                row = json.loads(line)
                kind = row["record_kind"]
                seen[kind] += 1
                if kind in accepted_kinds and row["status"] != "ERROR":
                    rid = native_id(row)
                    if rid in filtered[kind]:
                        raise ValueError(f"duplicate native record identity: {source}/{kind}/{rid}")
                    filtered[kind][rid] = (offset, field_view(source, kind, row["knowledge"]))
                offset += len(line)
        if digest.hexdigest() != locked[source]["sha256"]:
            raise ValueError(f"hash mismatch: {path}")
        index[source] = filtered
        counts[source] = dict(seen)
        print(f"indexed {source}: {sum(seen.values()):,} source rows", flush=True)
    return index, counts


class Components:
    def __init__(self, members):
        self.parent = {member: member for member in members}

    def root(self, member):
        current = member
        while self.parent[current] != current:
            parent = self.parent[current]
            self.parent[current] = self.parent[parent]
            current = parent
        return current

    def link(self, a, b):
        left, right = sorted((self.root(a), self.root(b)))
        self.parent[right] = left


def linked_ilis(index):
    groups = {}
    for source in (COW, OMW):
        by_ili = defaultdict(list)
        for native, (_, fields) in index[source]["synset"].items():
            ili = fields.get("ili")
            if ili and ILI.fullmatch(ili):
                by_ili[ili].append(native)
        groups[source] = by_ili
    return {
        c[0]: (ili, groups[OMW][ili][0]) for ili, c in groups[COW].items()
        if len(c) == 1 and len(groups[OMW].get(ili, ())) == 1
    }


def cow_groups(index, align):
    lexical, senses, synsets = (index[COW][kind] for kind in
                                ("lexical_entry", "lexical_sense", "synset"))
    comp = Components(synsets)
    records_by_synset = defaultdict(list)
    synset_for_sense = {key: row[1]["synset_id"] for key, row in senses.items()}
    for sid, (offset, k) in senses.items():
        synset = k["synset_id"]
        records_by_synset[synset].append(sid)
        for relation in k["relations"]:
            target = synset_for_sense.get(relation.get("target"))
            if target in synsets:
                comp.link(synset, target)
    edges = defaultdict(list)
    for sid, (_, k) in synsets.items():
        for relation in k["relations"]:
            target = relation.get("target")
            if target in synsets:
                edges[sid].append(target)
                comp.link(sid, target)
    first_form = {}
    for _, (_, entry) in lexical.items():
        entries = [synset_for_sense[sense] for sense in entry["senses"] if sense in senses]
        if not entries:
            continue
        for other in entries[1:]:
            comp.link(entries[0], other)
        for form in cow_forms(entry):
            predecessor = first_form.setdefault(form, entries[0])
            comp.link(entries[0], predecessor)
    by_root = defaultdict(list)
    for synset in synsets:
        by_root[comp.root(synset)].append(synset)
    groups, excluded = [], Counter()
    for root, ids in by_root.items():
        if len(ids) > 32:
            excluded["component_over_32_synsets"] += 1
            continue
        sense_ids = sorted(s for syn in ids for s in records_by_synset[syn])
        entry_ids = sorted({senses[s][1]["lexical_entry_id"] for s in sense_ids})
        form_sets = defaultdict(set)
        for sense in sense_ids:
            for form in cow_forms(lexical[senses[sense][1]["lexical_entry_id"]][1]):
                form_sets[form].add(sense)
        if not form_sets:
            excluded["without_chinese_forms"] += 1
            continue
        if len(sense_ids) + len(entry_ids) + len(ids) > 160:
            excluded["component_over_160_records"] += 1
            continue
        strata = set()
        if any(len(x) >= 2 for x in form_sets.values()):
            strata.add("polysemy")
        if any(len({senses[s][1]["lexical_entry_id"] for s in records_by_synset[x]}) >= 2 for x in ids):
            strata.add("shared_synset")
        if any(edges[x] or (senses[x][1]["relations"] if x in senses else []) for x in (*ids, *sense_ids)):
            strata.add("native_relation")
        if any(last != start for start in ids for mid in edges[start] for last in edges[mid]):
            strata.add("directed_two_hop")
        if any(x in align for x in ids):
            strata.add("exact_ili")
        if any(x not in align for x in ids):
            strata.add("non_alignment")
        family = f"COW:{root}"
        groups.append({"id": family, "forms": sorted(form_sets), "strata": sorted(strata),
                       "entries": entry_ids, "senses": sense_ids, "synsets": sorted(ids),
                       "split": hashed_split(family)})
    return groups, dict(excluded)


def choose_cow(groups):
    selected = []
    for split, quota in COW_QUOTAS.items():
        candidates = sorted((x for x in groups if x["split"] == split),
                            key=lambda x: score("cow-rank", x["id"]))
        selection = {}
        for stratum in ("directed_two_hop", "polysemy", "shared_synset", "native_relation",
                        "exact_ili", "non_alignment"):
            target = 7 if split == "TRAIN" else 2
            count = sum(stratum in g["strata"] for g in selection.values())
            for group in (g for g in candidates if stratum in g["strata"]):
                if count >= target or len(selection) >= quota:
                    break
                if group["id"] not in selection:
                    selection[group["id"]] = group
                    count += 1
        for group in candidates:
            if len(selection) >= quota:
                break
            selection.setdefault(group["id"], group)
        selected.extend(selection.values())
    return selected


def pos_category(pos):
    aliases = {"n": "N", "noun": "N", "v": "V", "verb": "V", "a": "A", "s": "A",
               "adj": "A", "adjective": "A", "r": "R", "adv": "R", "adverb": "R"}
    return aliases.get(pos)


def choose_hownet(index, cow):
    candidates = defaultdict(list)
    for native, (_, k) in index[HOW]["sememe_sense"].items():
        if isinstance(k["form"], str) and CJK.search(k["form"]):
            candidates[k["form"]].append((native, k))
    cow_join = defaultdict(set)
    for group in cow:
        for form in group["forms"]:
            cow_join[form].add(group["split"])
    by_split = defaultdict(list)
    excluded = Counter()
    for form, rows in candidates.items():
        if len(rows) > 12:
            excluded["form_over_12_senses"] += 1
            continue
        if not any(k["nested"] for _, k in rows):
            excluded["without_typed_nested_sense"] += 1
            continue
        ids = sorted(r[0] for r in rows)
        family = f"HowNet:{ids[0]}"
        split = next(iter(cow_join[form])) if len(cow_join[form]) == 1 else hashed_split(family)
        strata = ["nested_sememe"] + (["polysemy"] if len(rows) > 1 else [])
        if cow_join[form]:
            strata.append("cross_resource_overlap")
        by_split[split].append({"id": family, "forms": [form], "strata": strata,
                                "split": split, "senses": ids})
    selected = []
    for split, quota in HOW_QUOTAS.items():
        ordered = sorted(by_split[split], key=lambda g: score("how-rank", g["id"]))
        selected_here = {}
        for stratum, limit in [("cross_resource_overlap", 16 if split == "TRAIN" else 6),
                               ("polysemy", 20 if split == "TRAIN" else 7)]:
            window = [g for g in ordered if stratum in g["strata"]][:limit]
            selected_here.update((g["id"], g) for g in window)
        for group in ordered:
            if len(selected_here) >= quota:
                break
            selected_here.setdefault(group["id"], group)
        selected.extend(selected_here.values())
    return selected, {key: len(by_split[key]) for key in SPLITS}, dict(excluded)


def pick_rows(normalized, locked, members, *, require_line_hash=False):
    """Read actual normalized source records at frozen byte offsets, not cached answers."""
    result = {}
    by_source = defaultdict(list)
    for member in members:
        by_source[member["source_id"]].append(member)
    for source, selection in by_source.items():
        path = normalized / locked[source]["path"]
        if path.stat().st_size != locked[source]["bytes"]:
            raise ValueError("pinned source file size changed")
        with path.open("rb") as file:
            for member in sorted(selection, key=lambda m: m["offset"]):
                file.seek(member["offset"])
                line = file.readline()
                expected = member.get("normalized_line_sha256")
                if require_line_hash and not expected:
                    raise ValueError("missing frozen normalized line hash")
                if expected not in (None, sha(line)):
                    raise ValueError("frozen normalized record bytes differ")
                row = json.loads(line)
                key = (source, member["kind"], member["native_record_id"])
                if (native_id(row) != key[2] or row["record_kind"] != key[1] or
                        row["provenance"]["source_records"][0]["source_id"] != key[0] or key in result):
                    raise ValueError("invalid frozen source record selection")
                member["normalized_line_sha256"] = sha(line)
                prov = row["provenance"]["source_records"][0]
                identity = {"source_version": prov["version"],
                            "source_file_sha256": prov["source_file_sha256"],
                            "source_file_path": prov["path"]}
                if require_line_hash and any(member.get(field) != val for field, val in identity.items()):
                    raise ValueError("frozen source identity changed")
                member.update(identity)
                result[key] = row
    return result


def make_membership(index, counts, normalized, locked, lock):
    align = linked_ilis(index)
    families, cow_excluded = cow_groups(index, align)
    cow = choose_cow(families)
    how, how_eligible, how_excluded = choose_hownet(index, cow)
    members = []

    def add(source, kind, native, family, split, why):
        members.append({"source_id": source, "kind": kind, "native_record_id": native,
                        "family_id": family, "split": split, "strata": sorted(why),
                        "selection_rationale": "frozen source-family closure" if source == COW else
                                               "versioned linked source / pedagogical support",
                        "offset": index[source][kind][native][0]})

    selected_align = {}
    for g in cow:
        for kind, ids in (("lexical_entry", g["entries"]), ("lexical_sense", g["senses"]),
                          ("synset", g["synsets"])):
            for native in ids:
                add(COW, kind, native, g["id"], g["split"], g["strata"])
        for native in g["synsets"]:
            if native in align:
                ili, target = align[native]
                selected_align[native] = [ili, target]
                add(OMW, "synset", target, g["id"], g["split"], ["exact_ili_reference"])
    for g in how:
        for native in g["senses"]:
            add(HOW, "sememe_sense", native, g["id"], g["split"], g["strata"])
    early = pick_rows(normalized, locked, members)
    labels_by_split = defaultdict(set)
    for m in members:
        if m["kind"] == "sememe_sense":
            tree = early[(HOW, "sememe_sense", m["native_record_id"])]["knowledge"]["definition_tree"]
            labels_by_split[m["split"]].update(node["name"] for node in tree_nodes(tree))
    sememe_home = {}
    for split in SPLITS:
        for label in sorted(labels_by_split[split] & index[HOW]["sememe"].keys()):
            if label not in sememe_home:
                sememe_home[label] = split
                add(HOW, "sememe", label, f"HowNet:sememe:{label}", split, ["sememe_catalogue"])
    for native, (_, k) in index[HOW]["sememe_relation"].items():
        if k["source"] in sememe_home and sememe_home[k["source"]] == sememe_home.get(k["target"]):
            split = sememe_home[k["source"]]
            add(HOW, "sememe_relation", native, f"HowNet:taxonomy:{k['source']}", split,
                ["native_sememe_taxonomy"])
    return {"plan": {
        "algorithm": VERSION, "seed": SEED, "cohort_source_counts": counts,
        "COW_eligible_family_count": len(families), "COW_exclusions": cow_excluded,
        "HowNet_eligible_by_split": how_eligible, "HowNet_exclusions": how_excluded,
        "exact_unique_ILI_full_count": len(align), "selected_COW_family_count": len(cow),
        "selected_HowNet_family_count": len(how), "lock": lock,
    }, "record_membership": sorted(members, key=lambda x: (x["split"], x["source_id"], x["kind"], x["native_record_id"])),
        "exact_ili": selected_align}



def knowledge_id(source, version, kind, native, qualifier=""):
    return f"nlpk:{kind}:{fingerprint(source, version, kind, native, qualifier)}"


def fact_builder(row, resources, kind, *, qualifier="", status="CANDIDATE", surface_forms=(),
                 native_label=None, native_relation=None, target_ids=(), attributes=None,
                 dependencies=(), other_rows=()):
    def evidence(item):
        p = item["provenance"]["source_records"][0]
        resource = resources[p["source_id"]]
        return {"source_id": p["source_id"], "version": p["version"], "record_id": p["record_id"],
                "file_path": p["path"], "file_sha256": p["source_file_sha256"],
                "source_url": resource["source_url"], "source_release": resource.get("upstream_ref"),
                "license_ref": resource["rights"]["data_license"], "license_url": resource["license_url"],
                "transformation": VERSION, "attribution": resource["rights"]["attribution"],
                "redistribution_status": resource["rights"]["redistribution_derived"],
                "source_locator": p["locator"]}

    lineage = [evidence(item) for item in (row, *other_rows)]
    p = lineage[0]
    return {
        "knowledge_id": knowledge_id(p["source_id"], p["version"], kind, p["record_id"], qualifier),
        "kind": kind, "source_identity": {"source_id": p["source_id"], "version": p["version"],
            "native_record_id": p["record_id"], "file_path": p["file_path"], "file_sha256": p["file_sha256"]},
        "content_origin": "derived_from_external_source", "status": status,
        "surface_forms": list(surface_forms), "native_label": native_label, "native_relation": native_relation,
        "target_ids": list(target_ids), "attributes": attributes or {}, "source_lineage": lineage,
        "evidence_ids": [f"nlpk:source:{fingerprint(x['source_id'], x['version'], x['record_id'], x['file_sha256'])}"
                         for x in lineage],
        "dependencies": sorted(set(dependencies)),
    }


def project(membership, rows, resources):
    """Normalize only frozen rows into typed teaching facts with native links."""
    owners = {(m["source_id"], m["kind"], m["native_record_id"]): m
              for m in membership["record_membership"]}
    items = []
    strata_for_id = {}
    exact = membership["exact_ili"]

    def kid(key, kind, qualifier=""):
        member = owners[key]
        return knowledge_id(key[0], member["source_version"], kind, key[2], qualifier)

    def emit(key, kind, **fields):
        member = owners[key]
        f = fact_builder(rows[key], resources, kind, **fields)
        items.append({"split": member["split"], "family_id": member["family_id"], "item": f})
        strata_for_id[f["knowledge_id"]] = member["strata"]
        return f

    by_surface_and_pos = defaultdict(list)
    hownet_senses = []

    def native_target(key, original, target_kind):
        target_key = (key[0], target_kind, original)
        if target_key in owners and owners[target_key]["split"] == owners[key]["split"]:
            return target_key
        return None

    for key, row in sorted(rows.items()):
        source, kind, native = key
        k = row["knowledge"]
        if kind == "lexical_entry":
            forms = cow_forms(k)
            form_ids = [
                emit(key, "SURFACE_FORM", qualifier=form, native_label=form, surface_forms=[form],
                     attributes={"projection": "observed spelling"})["knowledge_id"]
                for form in forms]
            emit(key, "LEXICAL_ENTRY", native_label=k["lemma"], surface_forms=forms,
                 attributes={"pos": k["pos"], "native_forms": k["forms"], "native_senses": k["senses"]},
                 dependencies=form_ids)
        elif kind == "lexical_sense":
            entry_key = (source, "lexical_entry", k["lexical_entry_id"])
            synset = (source, "synset", k["synset_id"])
            forms = cow_forms(rows[entry_key]["knowledge"])
            sense = emit(key, "SENSE", native_label=k["lemma"], surface_forms=forms,
                         target_ids=[kid(synset, "SYNSET")],
                         attributes={"pos": k["pos"], "native_lexical_entry_id": k["lexical_entry_id"],
                                     "native_synset_id": k["synset_id"], "native_relations": k["relations"]},
                         dependencies=[kid(entry_key, "LEXICAL_ENTRY"), kid(synset, "SYNSET")])
            pos = pos_category(k["pos"])
            if pos:
                for form in forms:
                    by_surface_and_pos[(owners[key]["split"], form, pos)].append((key, sense))
        elif kind == "synset":
            selected = [kid((source, "lexical_sense", m), "SENSE") for m in k["members"]
                        if (source, "lexical_sense", m) in rows]
            emit(key, "SYNSET", target_ids=selected,
                 attributes={"ili": k["ili"], "pos": k["pos"], "reference_only": source == OMW,
                             "ili_status": ("REFERENCE" if source == OMW else
                                            "EXACT_UNIQUE" if native in exact else "NO_UNIQUE_ILI"),
                             "native_sense_members": k["members"], "native_relations": k["relations"],
                             "definitions": k["definitions"] if source == COW else []})
        elif kind == "sememe":
            emit(key, "SEMEME", native_label=k["sememe_id"], surface_forms=[k["forms"]["zh"]],
                 attributes={"forms": k["forms"], "source_count": k["source_count"]})
        elif kind == "sememe_sense":
            form = k["forms"]["zh"]
            orth = emit(key, "SURFACE_FORM", native_label=form, surface_forms=[form],
                        qualifier=form, attributes={"projection": "observed spelling"})
            entry = emit(key, "LEXICAL_ENTRY", native_label=form, surface_forms=[form],
                         attributes={"projection": "HowNet source sense lexical view", "pos": k["pos"]},
                         dependencies=[orth["knowledge_id"]])
            tree = k["definition_tree"]
            labels = sorted({node["name"] for node in tree_nodes(tree)})
            references, observed_only = [], []
            for label in labels:
                sememe_key = native_target(key, label, "sememe")
                if sememe_key:
                    references.append(kid(sememe_key, "SEMEME"))
                else:
                    observed_only.append(label)
            sense = emit(key, "SENSE", native_label=form, surface_forms=[form], attributes={
                "pos": k["pos"], "sememe_tree": tree, "sememe_reference_ids": references,
                "annotation_only_sememe_labels": observed_only},
                dependencies=[entry["knowledge_id"], *references])
            hownet_senses.append((key, sense))
        elif kind == "sememe_relation":
            start = kid((HOW, "sememe", k["source"]), "SEMEME")
            end = kid((HOW, "sememe", k["target"]), "SEMEME")
            emit(key, "RELATION", native_relation=k["source_relation"], target_ids=[start, end],
                 attributes={"relation_scheme": "HOWNET:TAXONOMY", "source_target": k["target"]},
                 dependencies=[start, end])
        else:
            raise ValueError(f"unhandled selected source kind {kind}")

    for key, row in sorted(rows.items()):
        source, kind, native = key
        if source != COW or kind not in {"lexical_sense", "synset"}:
            continue
        endpoint_kind = "SENSE" if kind == "lexical_sense" else "SYNSET"
        for ordinal, relation in enumerate(row["knowledge"]["relations"]):
            target = native_target(key, relation.get("target"), kind)
            if target:
                start, end = kid(key, endpoint_kind), kid(target, endpoint_kind)
                emit(key, "RELATION", qualifier=f"{ordinal}", native_relation=relation["relType"],
                     target_ids=[start, end], dependencies=[start, end],
                     attributes={"relation_scheme": "COW:WN-LMF:1.4", "source_attributes": relation})
        if kind == "synset" and native in exact:
            ili, target_native = exact[native]
            target = (OMW, "synset", target_native)
            root, end = kid(key, "SYNSET"), kid(target, "SYNSET")
            if row["knowledge"]["ili"] != ili or rows[target]["knowledge"]["ili"] != ili:
                raise ValueError("frozen exact crosswalk evidence does not match source")
            emit(key, "CROSSWALK_CANDIDATE", qualifier=target_native, native_label=ili,
                 native_relation="source_exact_ili", target_ids=[root, end], dependencies=[root, end],
                 attributes={"match_method": "EXACT_UNIQUE_ILI", "ili": ili,
                             "global_cardinalities": {COW: 1, OMW: 1}},
                 other_rows=[rows[target]])

    for how_key, how_fact in hownet_senses:
        spelling = how_fact["surface_forms"][0]
        pos = pos_category(how_fact["attributes"]["pos"]["zh"])
        for cow_key, cow_fact in by_surface_and_pos[(owners[how_key]["split"], spelling, pos)]:
            start, end = cow_fact["knowledge_id"], how_fact["knowledge_id"]
            emit(cow_key, "CROSSWALK_CANDIDATE", qualifier=how_key[2] + ":" + spelling, status="AMBIGUOUS",
                 native_label=spelling, native_relation="orthography_compatible_pos_candidate",
                 target_ids=[start, end], dependencies=[start, end], other_rows=[rows[how_key]],
                 attributes={"match_method": "SHARED_SPELLING", "spelling": spelling,
                             "matched_pos_category": pos})
    items.sort(key=lambda line: (line["split"], line["family_id"], line["item"]["knowledge_id"]))
    indexed = {row["item"]["knowledge_id"]: row for row in items}
    if len(indexed) != len(items):
        raise ValueError("duplicate projected knowledge identity")
    for line in items:
        item = line["item"]
        for ref in (*item["dependencies"], *item["target_ids"]):
            if ref not in indexed or indexed[ref]["split"] != line["split"]:
                raise ValueError("missing or cross-split knowledge dependency")
    consumed = {(f["source_identity"]["source_id"], f["source_identity"]["native_record_id"])
                for f in (r["item"] for r in items)}
    missed = [(s, k, n) for s, k, n in owners if (s, n) not in consumed]
    if missed:
        raise ValueError(f"source selection contains silent projected row loss ({len(missed)})")
    forms = {surface for row in items if row["item"]["kind"] == "SENSE"
             for surface in row["item"]["surface_forms"]}
    stats = {
        "distinct_chinese_surface_forms": len(forms), "native_records": len(rows), "knowledge_items": len(items),
        "native_records_per_split": dict(Counter(m["split"] for m in owners.values())),
        "native_records_by_source": dict(Counter(m["source_id"] for m in owners.values())),
        "knowledge_items_per_split": dict(Counter(x["split"] for x in items)),
        "knowledge_items_per_kind": dict(Counter(x["item"]["kind"] for x in items)),
        "crosswalks_per_method": dict(Counter(x["item"]["attributes"]["match_method"]
                                             for x in items if x["item"]["kind"] == "CROSSWALK_CANDIDATE")),
        "families_per_stratum": {st: len({m["family_id"] for m in owners.values() if st in m["strata"]})
                                for st in sorted({st for m in owners.values() for st in m["strata"]})},
        "silent_record_loss": 0,
    }
    result = dict(membership)
    result.update({"items": items, "stats": stats})
    return result


def publishable_manifest(result, path):
    all_members = result["record_membership"]
    splits = {split: {
        "record_members": sum(r["split"] == split for r in all_members),
        "membership_sha256": sha(canonical([r for r in all_members if r["split"] == split])),
        "knowledge_items_sha256": sha(canonical([r for r in result["items"] if r["split"] == split])),
    } for split in SPLITS}
    catalogue = {"data_disposition": "LOCAL_ONLY", "cohort_payload_sha256": sha(canonical(result) + b"\n"),
                 "plan": result["plan"], "stats": result["stats"], "splits": splits,
                 "private_membership": "private/membership.json",
                 "private_payload": "private/cohort.json"}
    write_json(path, catalogue)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("build", "live"))
    parser.add_argument("--normalized", required=True, type=Path)
    parser.add_argument("--resource-manifest", required=True, type=Path)
    parser.add_argument("--membership", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--public-manifest", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    resources, locked, lock = source_locks(args.normalized, args.resource_manifest)
    if args.mode == "build":
        if args.membership.exists():
            raise FileExistsError(args.membership)
        index, counts = index_corpora(args.normalized, locked)
        membership = make_membership(index, counts, args.normalized, locked, lock)
    else:
        membership = read_json(args.membership)
        if membership["plan"]["lock"] != lock:
            raise ValueError("source version lock differs from frozen membership")
    rows = pick_rows(args.normalized, locked, membership["record_membership"],
                     require_line_hash=args.mode == "live")
    result = project(membership, rows, resources)
    if args.mode == "build":
        write_json(args.membership, membership)
    write_json(args.output, result)
    if args.public_manifest:
        publishable_manifest(result, args.public_manifest)
    print(json.dumps(result["stats"], ensure_ascii=False, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
