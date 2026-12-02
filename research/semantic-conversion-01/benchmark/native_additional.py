"""MCL-WiC and RiSAWOZ native evaluator-only probes over the frozen V2 runtime.

Codex, 2026-12-02. No source files or gold leave the evaluator. Supported
projections abstain when evidence is incomparable in native namespaces.
"""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from zipfile import ZipFile

from overlap_recheck import CrossReference, PARENT_SHA256, fingerprint, folded, scan_parent

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scv2.engine import Engine


LOCKS = {
    "SemEval-2021_MCL-WiC_all-datasets.zip":
        "595008e12a88c701850ddd0ca1e42d2a3385d51a6bac451f358f2d770b0ce6e0",
    "SemEval-2021_MCL-WiC_test-gold-data.zip":
        "e94a0acbf035610c86efa327dcf156159159e2c37627e78b64098a7242f11e62",
    "task1-data-NLU.zip":
        "d632acf91cdd91e14e3c5da7ea6874557cb527d4ccc73037660243b1b0614d46",
}
CONTACT = re.compile(r"\d{7,}|(?:\d{3,4}[-－]\d{5,})|[A-Za-z0-9_.+-]+@[A-Za-z0-9_.+-]+\.[a-zA-Z]+")
CONTACT_SLOTS = ("电话", "邮箱", "邮编", "手机号", "email")
# Domain correspondences are scoped to the RiSAWOZ evaluation projection.
# Evidence is read from typed graph entities, never the target annotation.
DOMAIN_TERMS = {
    "酒店": {"酒店", "旅馆", "宾馆"},
    "旅游景点": {"景点", "旅游景点"},
    "餐厅": {"餐馆", "餐厅", "饭店"},
    "火车": {"火车", "列车", "高铁", "火车票"},
    "飞机": {"飞机", "航班", "机票"},
    "天气": {"天气"},
    "电视剧": {"电视剧"},
    "电影": {"电影"},
    "电脑": {"电脑", "笔记本电脑", "台式机"},
    "医院": {"医院"},
    "汽车": {"汽车"},
    "辅导班": {"辅导班"},
}
REQUEST_FRAMES = {"ask-content", "ask-price", "request", "book-service"}
INFORM_FRAMES = {"has-property", "measure", "is", "located-in", "exist", "possess"}


def zip_receipt(path):
    actual = fingerprint(path)
    if actual != LOCKS[path.name]:
        raise ValueError("native source versions or bytes changed")
    with ZipFile(path) as archive:
        if archive.testzip() is not None:
            raise ValueError("native source CRC failed")
    return {"sha256": actual, "bytes": path.stat().st_size, "crc_verified": True}


def read_member(archive, member):
    with ZipFile(archive) as index:
        body = index.read(member)
    return json.loads(body), {"member": member, "sha256": sha256(body).hexdigest(), "bytes": len(body)}


def graph_walk(value):
    if isinstance(value, dict):
        yield value
        for item in value.values():
            yield from graph_walk(item)
    elif isinstance(value, list):
        for item in value:
            yield from graph_walk(item)


def native_sense(engine, cached_graph, text, start, end):
    # A native definition digest and a HowNet/COW ID cannot be equated.
    scoped = engine.sources.contextual_senses(text, start, end)
    if scoped["status"] == "RESOLVED":
        return "MICLS", scoped["selection"]["sense"]
    if scoped["status"] == "AMBIGUOUS":
        return None
    target = text[start:end]
    if text.count(target) != 1:
        return None
    graph = cached_graph(text)
    if graph is None:
        return None
    choices = set()
    for node in graph_walk(graph):
        identity = node.get("sense")
        if node.get("kind") != "entity" or node.get("name") != target or not identity:
            continue
        if ":HOWNET-OPEN:" in identity:
            choices.add(("HOWNET-OPEN", identity))
        elif ":COW-1.1:" in identity:
            choices.add(("COW-1.1", identity))
    return choices.pop() if len(choices) == 1 else None


def mcl_pairs(project):
    directory = project / "build/semantic-resource-02/private/downloads/MCL-WIC"
    data_archive = directory / "SemEval-2021_MCL-WiC_all-datasets.zip"
    gold_archive = directory / "SemEval-2021_MCL-WiC_test-gold-data.zip"
    receipts = {path.name: zip_receipt(path) for path in (data_archive, gold_archive)}
    pairs = {}
    for split in ("dev", "test"):
        prefix = f"MCL-WiC/{split}/multilingual/{split}.zh-zh"
        data, input_pin = read_member(data_archive, prefix + ".data")
        gold, gold_pin = read_member(data_archive if split == "dev" else gold_archive,
                                     prefix + ".gold" if split == "dev" else "test.zh-zh.gold")
        by_id = {row["id"]: row["tag"] for row in gold}
        if (len(data) != 1000 or len(by_id) != len(gold) or len(gold) != len(data)
                or {row["id"] for row in data} != set(by_id) or set(by_id.values()) != {"T", "F"}):
            raise ValueError("unexpected official MCL-WiC Chinese paired dataset")
        pairs[split] = (data, by_id, input_pin, gold_pin)
    return pairs, receipts


def risa_rows(project):
    path = project / "build/semantic-content-02/private/extra-sources/RISAWOZ/task1-data-NLU.zip"
    outer_pin = zip_receipt(path)
    data, test_pin = read_member(path, "task1-data-NLU/test_data.json_all")
    stats, groups, label_counts = Counter(), defaultdict(list), Counter()
    for row in data:
        tokens, bio, _, annotations, history = row
        stats["native_rows"] += 1
        stats["empty_history_boundaries"] += not history
        for frame in annotations:
            if len(frame) != 4 or not all(isinstance(value, str) for value in frame):
                raise ValueError("invalid official RiSAWOZ native gold tuple")
            label_counts[frame[0]] += 1
        text = "".join(tokens)
        if len(tokens) != len(bio) or not folded(text):
            stats["skip_no_native_token_alignment"] += 1
            continue
        if CONTACT.search(text) or any(CONTACT.search(value) or any(term in slot for term in CONTACT_SLOTS)
                                       for _, _, slot, value in annotations):
            stats["skip_contact_scope"] += 1
            continue
        labels = frozenset((intent, domain) for intent, domain, _, _ in annotations if intent and domain)
        if not labels:
            stats["skip_no_gold_labels"] += 1
            continue
        groups[folded(text)].append((text, labels))
    inputs = []
    for group in groups.values():
        if len({labels for _, labels in group}) != 1:
            stats["skip_context_dependent_inconsistent_surface"] += len(group)
            continue
        stats["skip_repeated_surface"] += len(group) - 1
        inputs.append(group[0])
    return inputs, {"archive": outer_pin, "test_member": test_pin, "native_counts": dict(stats),
                    "source_gold_intents_all_rows": dict(label_counts)}


def mcl_evaluate(pairs, engine, parse_only, cross_reference):
    output = {}
    for split, (rows, labels, inputs, gold) in pairs.items():
        metrics = Counter()
        channels = Counter()
        for row in rows:
            metrics["official_pairs"] += 1
            spans, comparable = [], True
            for side in (1, 2):
                text = row[f"sentence{side}"]
                start, stop = int(row[f"start{side}"]), int(row[f"end{side}"])
                if not 0 <= start < stop <= len(text) or text[start:stop] != row["lemma"]:
                    metrics["out_of_bounds_or_lemma_disagreement_sides"] += 1
                    comparable = False
                spans.append((text, start, stop))
            if not comparable:
                metrics["excluded_incompatible_native_target"] += 1
                continue
            if any(cross_reference.matches.get(text) for text, _, _ in spans):
                metrics["excluded_compiled_prior_text_overlap"] += 1
                continue
            metrics["eligible_pairs"] += 1
            left, right = [native_sense(engine, parse_only, *side) for side in spans]
            metrics["sides_with_selected_comparable_native_record"] += bool(left) + bool(right)
            if left is None or right is None:
                metrics["abstained_missing_native_evidence"] += 1
                continue
            if left[0] != right[0]:
                metrics["abstained_native_namespace_incomparable"] += 1
                continue
            predicted = "T" if left[1] == right[1] else "F"
            answer = labels[row["id"]]
            metrics["decisions"] += 1
            metrics["correct"] += predicted == answer
            metrics[f"gold_{answer}_predicted_{predicted}"] += 1
            channels[left[0]] += 1
        output[split] = {"counts": dict(metrics), "same_namespace_decisions": dict(channels),
                         "inputs_pin": inputs, "gold_pin": gold}
    return output


def risa_act(graph):
    if not graph:
        return None
    nodes = list(graph_walk(graph))
    names = {node.get("name") for node in nodes if node.get("kind") == "entity"}
    domains = {domain for domain, aliases in DOMAIN_TERMS.items() if names & aliases}
    if len(domains) != 1:
        return None
    children = graph.get("args", ())
    if graph.get("operator") == "question" and len(children) == 1 and children[0].get("kind") == "event":
        return ("Request", next(iter(domains)))
    if graph.get("kind") != "event":
        return None
    frame = graph.get("predicate")
    if frame in REQUEST_FRAMES:
        return ("Request", next(iter(domains)))
    if frame in INFORM_FRAMES:
        return ("Inform", next(iter(domains)))
    return None


def risa_evaluate(rows, prior_report, parse_only, cross_reference):
    metrics = Counter()
    labels = Counter()
    predictions = Counter()
    for text, gold in rows:
        if cross_reference.matches.get(text):
            metrics["excluded_prior_text_overlap"] += 1
            continue
        metrics["eligible_distinct_raw_utterances"] += 1
        if not any(intent in {"Request", "Inform"} and domain in DOMAIN_TERMS for intent, domain in gold):
            metrics["out_of_projection_scope_gold"] += 1
        else:
            metrics["at_least_one_projectable_gold_act"] += 1
        labels.update(intent for intent, _ in gold)
        graph = parse_only(text)
        metrics["resolved_graphs"] += graph is not None
        predicted = risa_act(graph)
        if predicted is None:
            metrics["abstained_no_projectable_act"] += 1
            continue
        metrics["native_act_decisions"] += 1
        metrics["native_intent_domain_correct"] += predicted in gold
        metrics["native_full_act_set_exact"] += gold == {predicted}
        predictions[predicted[0]] += 1
    return {**prior_report, "counts": dict(metrics), "evaluated_gold_intents": dict(labels),
            "predicted_intents": dict(predictions),
            "score_scope": "single-utterance intent+domain subset from fully resolved graph only; "
                           "no speaker, coreference, whole-session or native slots asserted"}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, type=Path)
    parser.add_argument("--source-db", required=True, type=Path)
    parser.add_argument("--overlay", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--suite", choices=("both", "mcl", "risa"), default="both")
    args = parser.parse_args()
    freeze = json.loads((ROOT / "evidence/RELEASE_FREEZE.json").read_bytes())
    if any(fingerprint(ROOT / path) != locked for path, locked in freeze["files"].items()):
        raise ValueError("runtime files differ from frozen release")
    if fingerprint(args.source_db) != PARENT_SHA256 or fingerprint(args.overlay) != freeze["source_overlay"]["sha256"]:
        raise ValueError("student data differs from frozen release")

    inputs, report = [], {}
    if args.suite in {"both", "mcl"}:
        mcl, mcl_pins = mcl_pairs(args.project)
        inputs.extend({"turns": [row["sentence1"], row["sentence2"]]}
                      for rows, _, _, _ in mcl.values() for row in rows)
    if args.suite in {"both", "risa"}:
        risa, risa_pins = risa_rows(args.project)
        inputs.extend({"turns": [text]} for text, _ in risa)
    target = CrossReference({"native_probes": inputs})
    prior_scan, _ = scan_parent(args.source_db.resolve(), target)
    engine = Engine(args.source_db, overlay=args.overlay)

    @lru_cache(maxsize=8192)
    def parse_only(text):
        parsed = engine.parse(text, route="b")
        return parsed["graph"] if parsed["status"] == "RESOLVED" else None

    try:
        if args.suite in {"both", "mcl"}:
            report["mcl_wic_zh_zh"] = {"archives": mcl_pins,
                                      "metrics": mcl_evaluate(mcl, engine, parse_only, target),
                                      "score_scope": "native target spans supplied; compare native IDs only; "
                                                     "exact equality is a selective sense-identity heuristic"}
        if args.suite in {"both", "risa"}:
            report["risawoz_test_all"] = risa_evaluate(risa, risa_pins, parse_only, target)
    finally:
        engine.sources.close()
    publish = {"scope": "aggregate, evaluator-private native corpora, no source example output",
               "release_id": freeze["release_id"], "route": "b", "prior_overlap_data": prior_scan,
               "official_data_used_to_change_runtime": False, "suites": report}
    with args.output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(publish, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write("\n")
    print(json.dumps({key: (item.get("counts") or {split: values["counts"]
                                                for split, values in item["metrics"].items()})
                      for key, item in report.items()}, ensure_ascii=False))


if __name__ == "__main__":
    main()
