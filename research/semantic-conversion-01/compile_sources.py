"""Build an immutable, local-only index of V2 source support contracts.

Codex, 2026-12-02. No test labels or original utterances are included.
"""
from argparse import ArgumentParser
from collections import Counter
from hashlib import file_digest, sha256
import json
from pathlib import Path
import sqlite3
import sys
from time import perf_counter
from unicodedata import normalize


EXPECTED_SC02_SHA = "42904e1a6b079d1635359253c8eac5bbd90dae3d9a4b98242da436c622e68991"
SC02_ROWS = {
    ("AS-SRL", "PREDICATE_OCCURRENCE"),
    ("DOCFEE", "EVENT_INSTANCE"),
    ("GCDT", "DISCOURSE_RELATION"),
    ("CROSSWOZ", "DIALOGUE_ACT"),
    ("CROSSWOZ", "DIALOGUE_STATE_UPDATE"),
    ("RISAWOZ-NLU", "SENTENCE_SEMANTIC_VIEW"),
    ("MICLS", "WSD_CONTEXT_OBSERVATION"),
}
# These are scoped compatibility mappings, not universal role equivalences.
DISC_RELATIONS = {
    "causal-cause": "causal",
    "causal-result": "causal",
    "contingency-condition": "condition",
    "adversative-contrast": "contrast",
    "adversative-concession": "concession",
    "joint-list": "coordination",
    "joint-disjunction": "disjunction",
    "joint-sequence": "sequence",
}
FINANCIAL_CUES = {
    "股权冻结": "冻结",
    "股权质押": "质押",
    "股东增持": "增持",
    "股东减持": "减持",
    "破产清算": "破产",
    "重大资产损失": "损失",
    "重大对外赔付": "赔付",
    "重大安全事故": "事故",
    "高层死亡": "死亡",
}
DOMAINS = {"景点": "景点", "旅游景点": "景点", "餐馆": "餐馆", "餐厅": "餐馆",
           "酒店": "酒店", "地铁": "地铁", "出租": "出租", "火车": "火车",
           "飞机": "飞机", "医院": "医院", "天气": "天气", "电影": "电影",
           "电视剧": "电视剧", "电脑": "电脑", "汽车": "汽车", "辅导班": "辅导班"}
ACTS = {"Inform": "inform", "Request": "request", "Recommend": "recommend",
        "Select": "select", "NoOffer": "no_offer"}
COW_POS = {"n": "N", "a": "ADJ", "s": "ADJ", "v": "V", "r": "ADV"}
# Features are teacher authored, with fixed direction and near-target windows.
# They only corroborate a compatible native candidate. Generic words like
# “的” and exact full sentences would leak identities and aren't features.
CONTEXT_MARKERS = {
    "financial": ("贷款", "存款", "借款", "利率", "柜台", "汇兑", "账户"),
    "travel": ("车站", "坐车", "乘客", "公交", "航班", "火车", "机票"),
    "computer": ("程序", "计算机", "服务器", "数据", "键盘", "网络"),
    "agricultural": ("栽种", "果园", "庄稼", "树苗", "耕种", "农民"),
    "health": ("医生", "治疗", "药物", "患者", "医院", "手术"),
    "educational": ("课堂", "学生", "老师", "学校", "成绩", "考试"),
}
DESCRIPTION_FEATURES = {
    "financial": ("金融", "借贷", "贷款", "机构", "银行", "货币"),
    "travel": ("交通", "行驶", "车站", "运输", "旅客", "火车"),
    "computer": ("计算机", "设备", "程序", "网络", "软件"),
    "agricultural": ("草本", "植物", "树木", "农业", "栽培", "农作物"),
    "health": ("诊疗", "身体", "疾病", "医疗", "药物", "医生"),
    "educational": ("教育", "考试", "学校", "教学", "学习"),
}
DDL = """
PRAGMA user_version=2;
CREATE TABLE lexical (
 form TEXT NOT NULL, identity TEXT NOT NULL, category TEXT NOT NULL,
 evidence TEXT NOT NULL, PRIMARY KEY(form,identity)
) WITHOUT ROWID;
CREATE TABLE contract (
 kind TEXT NOT NULL, key TEXT NOT NULL, source TEXT NOT NULL,
 pattern TEXT NOT NULL, examples TEXT NOT NULL, support INTEGER NOT NULL,
 PRIMARY KEY(kind,key,source,pattern)
) WITHOUT ROWID;
CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL) WITHOUT ROWID;
"""


def stable(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def file_hash(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def contract_rows(source, kind, payload):
    """Compile source-specific shape conditions without copying bound referents."""
    if source == "AS-SRL":
        roles = sorted(set(role["native_role"] for role in payload["roles"]))
        if roles:
            yield "valency", payload["predicate"], {
                "namespace": payload["annotation_scheme"], "native_attested_roles": roles}
    elif source == "DOCFEE":
        event_type = payload["event_type"]
        cue = FINANCIAL_CUES.get(event_type)
        if cue and payload["domain"] == "financial-disclosure":
            roles = sorted(set(role["native_role"] for role in payload["roles"]))
            if roles:
                yield "event", "financial-disclosure|" + cue, {
                    "scope": "financial-disclosure", "native_event_type": event_type,
                    "namespace": payload["annotation_scheme"], "native_attested_fields": roles}
    elif source == "GCDT":
        label = payload["native_label"]
        converted = DISC_RELATIONS.get(label)
        if converted:
            yield "discourse", converted, {"namespace": payload["annotation_scheme"],
                                           "relation": label,
                                           "orientation": payload["encoding_direction"],
                                           "nuclearity": payload["relation_kind"]}
    elif source == "CROSSWOZ":
        domain = DOMAINS.get(payload["domain"])
        if not domain:
            return
        if kind == "DIALOGUE_ACT":
            act = ACTS.get(payload["act"])
            if act:
                yield "dialogue", f"{act}|{domain}", {
                    "domain": domain, "namespace": "CrossWOZ/dialog_act",
                    "native_intent": payload["act"], "native_slot": payload["slot"],
                    "speaker": payload["speaker_role"]}
        else:
            shape = {"domain": domain, "namespace": "CrossWOZ/user_state",
                     "native_slot": payload["slot"]}
            if "before_filled" in payload and "after_filled" in payload:
                shape.update(filled_before=payload["before_filled"],
                             filled_after=payload["after_filled"])
            elif "before_status" in payload and "after_status" in payload:
                shape.update(status_before=payload["before_status"],
                             status_after=payload["after_status"])
            else:
                return
            yield "dialogue_slot", f"{domain}|{payload['slot']}", shape
    elif source == "RISAWOZ-NLU":
        for frame in payload["frames"]:
            act = ACTS.get(frame["intent"])
            domain = DOMAINS.get(frame["domain"])
            if act and domain:
                yield "dialogue", f"{act}|{domain}", {
                    "domain": domain, "namespace": payload["scheme"],
                    "native_intent": frame["intent"],
                    "native_slots": sorted(set(slot["slot"] for slot in frame["slots"])),
                    "speaker": "UNSPECIFIED"}
    elif source == "MICLS":
        # A training observation can add a contextual cue only around one
        # unambiguous target span. We store a definition digest, not text.
        spans = payload["target_spans"]
        if len(spans) != 1:
            return
        start, end = spans[0]
        text = payload["context"]
        form = payload["form"]
        for side, window in (("left", text[max(0, start - 8):start]), ("right", text[end:end + 8])):
            for feature, markers in CONTEXT_MARKERS.items():
                observed_markers = [marker for marker in markers if marker in window and marker != form]
                for marker in observed_markers:
                    for sense in payload["candidate_definitions"]:
                        description = sense["definition"].partition("：")[2] or sense["definition"]
                        if not any(item in description for item in DESCRIPTION_FEATURES[feature]):
                            continue
                        yield "micls_context", f"{form}|{side}|{marker}", {
                            "feature": feature, "namespace": payload["sense_scheme"],
                            "definition_sha256": sha256(sense["definition"].encode()).hexdigest(),
                            "native_supports": sense["licensed_match"]}


def add_contract(aggregator, source, kind, key, pattern, evidence):
    counter, witnesses = aggregator.setdefault((kind, key, source, stable(pattern)), (Counter(), []))
    counter["count"] += 1
    if len(witnesses) < 4 and evidence not in witnesses:
        witnesses.append(evidence)


def build_sc02(root, aggregator, stats):
    path = root / "build/semantic-content-02/private/release.sqlite"
    parent_sha = file_hash(path)
    if parent_sha != EXPECTED_SC02_SHA:
        raise ValueError("SC02 release SHA-256 did not match its published manifest")
    with sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True) as db:
        stats["parents"] = {"SC02": {"sha256": parent_sha, "bytes": path.stat().st_size}}
        stats["lazy_lexical_observations"] = db.execute(
            "SELECT count(*) FROM knowledge WHERE source='HOWNET-OPEN' AND kind='LEXICAL_SENSE_CLASS'"
        ).fetchone()[0]
        for source, native_kind in sorted(SC02_ROWS):
            ledger = stats["sources"].setdefault(source, Counter())
            for identity, body in db.execute("SELECT id,body FROM knowledge WHERE source=? AND kind=? ORDER BY id",
                                             (source, native_kind)):
                record = json.loads(body)
                native = record["source_lineage"][0]
                ledger["active_observations_examined"] += 1
                # Parent batch activation and frozen digest are both verified.
                if native["source_split"] != "train":
                    ledger["nontrain_skipped"] += 1
                    continue
                ledger["train_observations"] += 1
                seen = set()
                for kind, key, pattern in contract_rows(source, native_kind, record["semantic_payload"]):
                    identity_key = kind, key, stable(pattern)
                    if identity_key in seen:
                        continue
                    seen.add(identity_key)
                    add_contract(aggregator, source, kind, key, pattern, identity)
                    ledger["contract_applications"] += 1
                ledger["convertible"] += bool(seen)


def build_cow(root, db, aggregator, stats):
    directory = root / "build/nlp-foundation-01/normalized"
    manifest = json.loads((directory / "conversion_manifest.json").read_bytes())
    source = next(row for row in manifest["sources"] if row["source_id"] == "COW-1.1")
    path = directory / source["output"]["path"]
    actual = file_hash(path)
    if actual != source["output"]["sha256"] or path.stat().st_size != source["output"]["bytes"]:
        raise ValueError("normalized COW source pin mismatch")
    stats["parents"]["COW-1.1"] = {"sha256": actual, "bytes": path.stat().st_size,
                                   "version": source["version"]}
    ledger = stats["sources"].setdefault("COW-1.1", Counter())
    rows = []
    with path.open("rb") as stream:
        for line in stream:
            record = json.loads(line)
            ledger["observations_examined"] += 1
            knowledge = record["knowledge"]
            if record["record_kind"] == "synset":
                origin = knowledge["synset_id"]
                for relation in knowledge["relations"]:
                    native_relation, target = relation.get("relType"), relation.get("target")
                    if native_relation and target:
                        add_contract(aggregator, "COW-1.1", "lexical_relation",
                                     f"{native_relation}|{origin}",
                                     {"native_relation": native_relation, "source_synset": origin,
                                      "target": target, "direction": "native_from_to"},
                                     "OA:SCV2:EVIDENCE:COW-1.1:" + origin)
                        ledger["directed_synset_relation_applications"] += 1
                continue
            if record["record_kind"] != "lexical_sense":
                continue
            category = COW_POS.get(knowledge["pos"])
            form = normalize("NFC", knowledge["lemma"]).strip()
            native_id = knowledge["sense_id"]
            if not category or not form or len(form) > 24:
                ledger["unsupported_lexical_shape"] += 1
                continue
            witness = "OA:SCV2:EVIDENCE:COW-1.1:" + native_id
            rows.append((form, "OA:SCV2:SENSE:COW-1.1:" + native_id, category, witness))
            ledger["lexical_candidates"] += 1
            # Relations keep the native direction and source sense namespace.
            for relation in knowledge["relations"]:
                native_relation = relation.get("relType") or relation.get("type")
                target = relation.get("target")
                if native_relation and target:
                    add_contract(aggregator, "COW-1.1", "lexical_relation",
                                 f"{native_relation}|{form}",
                                 {"native_relation": native_relation, "source_sense": native_id,
                                  "target": target, "direction": "native_from_to"}, witness)
    db.executemany("INSERT INTO lexical VALUES(?,?,?,?)", rows)
    if ledger["observations_examined"] != source["records"]:
        raise ValueError("COW observed count differs from conversion manifest")


def syntax_contracts(sentence):
    tokens, children = sentence.tokens, sentence.children
    if any(token.upos == "VERB" and {"nsubj", "obj"} <=
           {child.relation for child in children.get(token.id, ())} for token in tokens.values()):
        yield "active", {"head_pos": "VERB", "native_features": ["nsubj", "obj"]}
    seen = set()
    for token in tokens.values():
        word = token.form
        label = token.relation
        if word in {"把", "将", "將"} and label in {"case", "mark", "aux"}:
            seen.add(("disposal", word, label))
        if word in {"被", "給", "给"} and label in {"case:pass", "aux:pass", "mark:pass"}:
            seen.add(("passive", word, label))
        if word == "被" and label in {"case", "mark", "aux"}:
            seen.add(("passive", word, label))
        if label.startswith("acl") and token.upos == "VERB":
            seen.add(("relative", None, label))
        if label == "conj":
            seen.add(("coordination", None, label))
        if label == "dislocated":
            seen.add(("topic", None, label))
        if label == "cop":
            seen.add(("copula", None, label))
        if word in {"哪", "哪些", "什麼", "什么", "誰", "谁", "是否", "嗎", "吗"}:
            seen.add(("question", word, label))
        if word in {"不", "沒", "没", "未", "沒有", "没有", "非"}:
            seen.add(("negation", word, label))
    for family, word, label in sorted(seen, key=repr):
        yield family, {"cue": word, "native_features": [label]}


def build_ud(root, aggregator, stats):
    prior_module = Path(__file__).resolve().parent.parent / "semantic-content-02"
    if not prior_module.is_dir():
        raise FileNotFoundError("co-checkout of versioned SC02 adapters required")
    sys.path.append(str(prior_module))
    from sources_grammar import checked_source, read_sentences

    receipt = root / "build/semantic-resource-02/private/UD-CHINESE-GSD.receipt.json"
    pin = json.loads(receipt.read_bytes())
    path, fingerprint = checked_source(root, "train", source="UD-CHINESE-GSD",
                                       commit=pin["commit"], licence=pin["data_license"])
    stats["parents"]["UD-CHINESE-GSD"] = {"sha256": fingerprint, "bytes": path.stat().st_size,
                                         "version": pin["commit"], "split": "train"}
    ledger = stats["sources"].setdefault("UD-CHINESE-GSD", Counter())
    diagnostics = Counter()
    for index, sentence in enumerate(read_sentences(path, diagnostics, fallback_chapter="gsd-train"), 1):
        ledger["train_observations"] += 1
        witness = f"OA:SCV2:EVIDENCE:UD-CHINESE-GSD:{fingerprint}:{index}"
        for family, pattern in syntax_contracts(sentence):
            add_contract(aggregator, "UD-CHINESE-GSD", "construction", family,
                         {"namespace": "UD/GSD", **pattern}, witness)
            ledger["contract_applications"] += 1
    stats["ud_parse_diagnostics"] = dict(diagnostics)


def compile_overlay(root, output, receipt):
    output = output.resolve()
    receipt = receipt.resolve()
    if output.exists() or receipt.exists():
        raise FileExistsError("keep earlier output and receipt; specify new paths")
    output.parent.mkdir(parents=True, exist_ok=True)
    receipt.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(".building.sqlite")
    if temporary.exists():
        raise FileExistsError("another build or an earlier failed build owns the temporary path")
    started = perf_counter()
    stats = {"schema_version": 2, "sources": {}, "external_model_calls": 0,
             "scope": "source labels and positive scoped attestations, source-side train splits only",
             "holdout_labels_read": 0}
    aggregator = {}
    db = sqlite3.connect(temporary)
    try:
        db.executescript(DDL)
        build_sc02(root, aggregator, stats)
        build_cow(root, db, aggregator, stats)
        build_ud(root, aggregator, stats)
        for (kind, key, source, pattern), (count_by, evidence) in sorted(aggregator.items()):
            count = count_by["count"]
            if kind == "micls_context" and count < 2:
                stats["sources"][source]["singleton_candidates_not_compiled"] += 1
                continue
            db.execute("INSERT INTO contract VALUES(?,?,?,?,?,?)",
                       (kind, key, source, pattern, stable(evidence), count))
            stats["sources"][source]["compiled_support_patterns"] += 1
        stats["compiled_cow_lexemes"] = db.execute("SELECT count(*) FROM lexical").fetchone()[0]
        stats["compiled_patterns"] = db.execute("SELECT count(*) FROM contract").fetchone()[0]
        stats["contract_kinds"] = dict(db.execute("SELECT kind,count(*) FROM contract GROUP BY kind"))
        for key in ("schema_version", "parents", "sources", "holdout_labels_read"):
            db.execute("INSERT INTO metadata VALUES(?,?)", (key, stable(stats[key])))
        db.commit()
        if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise ValueError("compiled overlay integrity check failed")
    finally:
        db.close()
    temporary.replace(output)
    stats["output"] = {"bytes": output.stat().st_size, "sha256": file_hash(output)}
    stats["seconds"] = round(perf_counter() - started, 3)
    receipt.write_text(json.dumps(stats, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                       encoding="utf-8")
    return stats


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--project", required=True, type=Path)
    cli.add_argument("--out", required=True, type=Path)
    cli.add_argument("--receipt", required=True, type=Path)
    args = cli.parse_args()
    print(stable(compile_overlay(args.project.resolve(), args.out, args.receipt)))
