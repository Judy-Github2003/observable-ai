"""Codex, 2026-12-03. Derive a read-only source-pinned valency sidecar from official train."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from gzip import GzipFile
from hashlib import file_digest, sha256
from pathlib import Path
import json
import sqlite3
from unicodedata import normalize


VERSION = "sse02.valency.train.v1"
UD = ("nlp-foundation-01/raw/ud-gsdsimp-r2.17/zh_gsdsimp-ud-train.conllu",
      "956636fe612a1166e8b19e7413fee2e73d68231aca2f0455be2c616b947d629d",
      "CC BY-SA 4.0 (treebank annotation)", "https://github.com/UniversalDependencies/UD_Chinese-GSDSimp/tree/r2.17")
AS = ("semantic-resource-02/private/downloads/AS-SRL/aishell_srl_train_data_audio.json",
      "9914f7bd5f00a1e1bb37ffed0278bf76585b2d28dfe6ebe99fa9b095affdfd8a",
      "Apache-2.0, source and annotation kept local",
      "https://github.com/fangfang123gh/SpeechSRL/tree/000c985a968580588176e383dd4767c2d7b2b2ab")
NATIVE = "semantic-conversion-02/private/evaluation/final-offline-paired/stage/state/source_contracts.sqlite"
NATIVE_NAMESPACE = "AS-SRL/Chinese PropBank 1.0"


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def sourced(build, asset):
    relative, expected, licence, upstream = asset
    path = build / relative
    actual = digest(path)
    if actual != expected:
        raise ValueError(f"official train bytes changed: {relative}")
    return path, {"path": relative, "sha256": actual, "bytes": path.stat().st_size,
                  "licence": licence, "upstream": upstream, "split": "train"}


def text_key(text):
    return sha256("".join(normalize("NFC", text).split()).encode()).hexdigest()


def sentences(path):
    fields = []
    meta = {}
    with path.open(encoding="utf-8-sig") as stream:
        for line in stream:
            line = line.rstrip("\n")
            if not line:
                if fields:
                    yield meta, fields
                fields, meta = [], {}
            elif line.startswith("# "):
                key, sep, value = line[2:].partition(" = ")
                if sep:
                    meta[key] = value
            else:
                row = line.split("\t")
                if len(row) != 10:
                    raise ValueError("invalid UD row width")
                if row[0].isdigit():
                    fields.append(row)
        if fields:
            yield meta, fields


def ud_observations(path, log, audit):
    seen = set()
    for meta, rows in sentences(path):
        audit["UD_sentences"] += 1
        sent_id = meta.get("sent_id")
        if sent_id is None or not meta.get("text"):
            audit["UD_sentence_identity_unavailable"] += 1
            continue
        content = text_key(meta["text"])
        if content in seen:
            audit["UD_duplicate_sentences"] += 1
            continue
        seen.add(content)
        by_head = defaultdict(list)
        for item in rows:
            by_head[item[6]].append(item)
        for row in rows:
            if row[3] != "VERB":
                continue
            i = int(row[0])
            children = by_head[row[0]]
            rel = defaultdict(list)
            for item in children:
                rel[item[7]].append(item)
            preceding_sub = [x for x in rel["nsubj"] if int(x[0]) < i]
            following_obj = [x for x in rel["obj"] if int(x[0]) > i and x[3] in {"NOUN","PROPN","PRON","NUM"}]
            following_iobj = [x for x in rel["iobj"] if int(x[0]) > i and x[3] in {"NOUN","PROPN","PRON"}]
            following_comp = [x for x in rel["ccomp"] if int(x[0]) > i]
            passive = bool(rel["aux:pass"] or rel["nsubj:pass"] or rel["obl:agent"] or rel["obl:patient"])
            opaque = bool(rel["compound:vo"] or rel["xcomp"] or not preceding_sub or passive)
            local = any(case[1] in {"在", "于"} for child in rel["obl"] for case in by_head[child[0]]
                        if int(child[0]) > i and case[7] == "case")
            shape = "OTHER"
            if not opaque and following_iobj and following_obj and len(following_iobj)==1 and len(following_obj)==1 and not following_comp:
                if int(following_iobj[0][0]) < int(following_obj[0][0]):
                    shape = "SVOO"
            elif not opaque and following_obj and len(following_obj)==1 and not rel["iobj"] and not rel["ccomp"]:
                shape = "SVO_LOC" if local else "SVO"
            elif not opaque and following_comp and len(following_comp)==1 and not rel["obj"] and not rel["iobj"]:
                overt_inside = any(t[7] == "nsubj" for t in by_head[following_comp[0][0]])
                if overt_inside:
                    shape = "SVCC"
            elif not opaque and not any(rel[label] for label in ("obj", "iobj", "ccomp", "obl:arg")):
                shape = "SV"
            form = normalize("NFC", row[1])
            record = {"source": "UD-GSDSIMP", "sentence_id": sent_id, "token": i, "surface": form,
                      "native_pos": row[4], "canonical_pos": row[3], "text_digest": content, "shape": shape,
                      "roles": [(x[0], x[7]) for x in children],
                      "proves_required": False, "passive": passive}
            log(record)
            audit["UD_VERB_observations"] += 1
            yield form, shape, f"UD-GSDSIMP:train:{sent_id}:{i}", (
                preceding_sub[0][1] if preceding_sub else None), bool(rel["obj"] or rel["iobj"] or rel["ccomp"] or rel["xcomp"])


def as_observations(path, log, audit):
    seen = set()
    with path.open(encoding="utf-8-sig") as stream:
        for line in stream:
            if not line.strip():
                continue
            row = json.loads(line)
            audit["AS_sentences"] += 1
            text = row["sentence"]
            content = text_key(text)
            if content in seen:
                audit["AS_duplicate_sentences"] += 1
                continue
            seen.add(content)
            for n, pred in enumerate(row["srl"]):
                audit["AS_predicates_read"] += 1
                a, b = pred["position"]
                normalized_form = normalize("NFC", pred["pred"])
                good = 0 < a <= b <= len(text) and text[a-1:b] == pred["pred"]
                for arg in pred["arguments"]:
                    x, y = arg["position"]
                    good &= 0 < x <= y <= len(text) and text[x-1:y] == arg["value"]
                if not good:
                    audit["AS_span_alignment_failure"] += 1
                    continue
                roles = defaultdict(list)
                for item in pred["arguments"]:
                    roles[item["role"]].append(item)
                l0 = len(roles["ARG0"]) == 1 and roles["ARG0"][0]["position"][-1] < a
                r1 = len(roles["ARG1"]) == 1 and roles["ARG1"][0]["position"][0] > b
                if l0 and r1 and not roles["ARG2"]:
                    tag = "ORDERED_01"
                elif l0 and not (roles["ARG1"] or roles["ARG2"]):
                    tag = "LEFT_0_WITHOUT_1_2"
                else:
                    tag = "OTHER"
                log({"source": "AS-SRL", "sentence_id": row["id"], "predicate": n, "surface": normalized_form,
                     "text_digest": content, "source_bounds": [a,b], "shape":tag, "proves_required":False,
                     "roles": [(x["role"], x["position"]) for x in pred["arguments"]]})
                audit["AS_predicate_observations"] += 1
                yield normalized_form, tag, f"AS-SRL:train:{row['id']}:{n}"


def native_counts(path):
    counts = Counter()
    invalid = 0
    supports = 0
    with sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True) as con:
        query = "SELECT key,pattern,examples,support FROM contract WHERE kind=? AND source=?"
        for surface, pattern, examples, support in con.execute(query, ("valency", "AS-SRL")):
            if json.loads(pattern).get("namespace") != NATIVE_NAMESPACE or not json.loads(examples) or support < 1:
                invalid += 1
                continue
            counts[normalize("NFC",surface)] += 1
            supports += support
    return counts, invalid, supports


def permissions(counts, subjects, witnesses):
    licensed = []
    contracts = [
        ("transitive", ("object",), "SVO", counts["UD:SVO"] + counts["UD:SVO_LOC"], "ORDERED_01"),
        ("transfer", ("recipient","object"), "SVOO", counts["UD:SVOO"], None),
        ("clausal-complement", ("content",), "SVCC", counts["UD:SVCC"], None),
        ("intransitive", (), "SV", counts["UD:SV"], "LEFT_0_WITHOUT_1_2"),
    ]
    for family, slots, shape, n, independent in contracts:
        primary = (2 if family == "transitive" else 3)
        authority = None
        if n >= primary and len(subjects[shape]) >= 2:
            authority = "UD_REPEATED_CONSTRUCTION"
        elif family == "transitive" and n and counts["AS:ORDERED_01"] >= 2:
            authority = "CROSS_RESOURCE_CORROBORATED"
        if family == "intransitive" and not (
                counts["UD:OVERT_COMPETING_ARGUMENT"] == 0 and counts["AS:LEFT_0_WITHOUT_1_2"] >= 2
                and counts["AS:ORDERED_01"] == 0 and n >= 4):
            authority = None
        if authority is None:
            continue
        source = "UD-GSDSIMP" if independent is None else "UD-GSDSIMP+AS-SRL" if (
            authority=="CROSS_RESOURCE_CORROBORATED" or family=="intransitive") else "UD-GSDSIMP"
        evidence = list(witnesses[f"UD:{shape}"])
        if shape=="SVO":
            evidence.extend(witnesses["UD:SVO_LOC"])
        if source.endswith("AS-SRL"):
            evidence.extend(witnesses["AS:"+independent])
        optional = ["location"] if family=="transitive" and counts["UD:SVO_LOC"]>=2 and counts["UD:SVO"]>=2 else []
        licensed.append({"family": family, "required":list(slots), "optional":optional,
                         "source":source,"authority":authority,"evidence":list(dict.fromkeys(evidence)),
                         "construction":shape, "confidence":"conservative_corpus_induction",
                         "necessary_in_this_construction_only":True, "absence_proves_incompleteness":False,
                         "contrasts":["Other senses and omitted roles remain unresolved.",
                                      "Unattested current-request shape cannot add permission.",
                                      "Semantic execution and world facts are outside this contract."]})
    return licensed


def write(path, data):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("x",encoding="utf8",newline="\n") as stream:
        json.dump(data,stream,ensure_ascii=False,sort_keys=True,separators=(",",":"))
        stream.write("\n")


def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument("--build",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--report",type=Path,required=True)
    p.add_argument("--observations",type=Path,required=True)
    args=p.parse_args()
    ud, ur=sourced(args.build,UD)
    spoken, sr=sourced(args.build,AS)
    native=args.build/NATIVE
    nc, bad_native, supports=native_counts(native)
    stats=Counter()
    counts=defaultdict(Counter)
    witnesses=defaultdict(lambda:defaultdict(list))
    subjects=defaultdict(lambda:defaultdict(set))
    args.observations.parent.mkdir(parents=True,exist_ok=True)
    with args.observations.open("xb") as raw:
        with GzipFile(fileobj=raw,mode="wb",mtime=0,filename="") as out:
            def log(record):
                out.write((json.dumps(record,ensure_ascii=False,sort_keys=True,separators=(",",":"))+"\n").encode())
            def put(word, key, identity):
                counts[word][key] += 1
                if len(witnesses[word][key]) < 8:
                    witnesses[word][key].append(identity)
            for form, shape, identity, subject, has_competing in ud_observations(ud,log,stats):
                put(form,"UD:"+shape,identity)
                if subject:
                    subjects[form]["SVO" if shape=="SVO_LOC" else shape].add(subject)
                counts[form]["UD:OVERT_COMPETING_ARGUMENT"] += has_competing
            for form, tag, identity in as_observations(spoken,log,stats):
                put(form,"AS:"+tag,identity)
    licenses=Counter()
    authorities=Counter()
    entries={}
    for form in sorted(set(counts)|set(nc)):
        table=counts[form]
        rows=permissions(table,subjects[form],witnesses[form])
        entries[form]={"counts":dict(table),"distinct_subjects":{k:len(v) for k,v in subjects[form].items()},
                       "licensed":rows,"native_contract_count":nc[form]}
        licenses.update(r["family"] for r in rows)
        authorities.update(r["authority"] for r in rows)
    assets={"UD":ur,"AS-SRL":sr,"compiled_AS-SRL":{"path":NATIVE,"sha256":digest(native),
              "bytes":native.stat().st_size,"distinct_forms":len(nc),"contracts":sum(nc.values()),
              "unmappable_contracts":bad_native,"train_support":supports,
              "use":"Correlated provenance audit, not counted as additional independent evidence."}}
    summary={"version":VERSION,"assets":assets,"counts":dict(stats),"observed_unique_forms":len(entries),
             "ud_unique_forms":sum(any(k.startswith("UD:") for k in row["counts"]) for row in entries.values()),
             "as_unique_forms":sum(any(k.startswith("AS:") for k in row["counts"]) for row in entries.values()),
             "released_forms":sum(bool(row["licensed"]) for row in entries.values()),
             "multi_licensed_forms":sum(len(row["licensed"])>1 for row in entries.values()),
             "form_only_alignment":True, "licenses_by_family":dict(licenses),"licenses_by_authority":dict(authorities),
             "observation_sha256":digest(args.observations), "no_development_or_test_inputs":True}
    write(args.output,{"version":VERSION,"entries":entries})
    write(args.report,summary|{"sidecar_sha256":digest(args.output)})
    print(json.dumps(summary,ensure_ascii=False,sort_keys=True))


if __name__=="__main__":
    main()
