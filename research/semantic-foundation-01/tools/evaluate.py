"""Stage and grade the SF01 model-free project-heldout examination.

Codex, 2026-12-01. Uses the parent study's pinned Debian isolation and the
actual frozen L2G projection entry. Gold never enters the student process.
"""
from argparse import ArgumentParser
import ast
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
from shutil import copy2, copytree
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory

from source_projection import COW_FORMS, MISSING, digest, write

ROOT = Path(__file__).resolve().parents[1]
PARENT_TOOLS = ROOT.with_name("nlp-knowledge-01") / "tools"
FIXTURE = ROOT / "tests" / "heldout.json"
FIXTURE_SHA = "7989edb73d0062cae85ed8621aad6760f65324a6f49a9c47c5f36e21ebe5179b"
LEGACY = {"BASELINE_FROZEN", "HAND_AUTHORED"}
LEGACY_COMMIT = "18c4879f72b700b25b27c47d2b437b5ef67ed130"
SQLITE_DEB = "libsqlite3-0_3.40.1-2+deb12u2_amd64.deb"
SQLITE_SHA = "a8d78b40e9b4e422224aeebfe0e4dfc243f6acf3532490b0c05480d4283d41e2"


def read(path):
    return json.loads(path.read_bytes())


def canonical(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def load_gold(lexicon):
    if digest(FIXTURE) != FIXTURE_SHA:
        raise ValueError("heldout document or expectation changed after authoring freeze")
    data = read(FIXTURE)
    vocabulary = [
        {"document_id": "COW-" + str(i + 1), "family": "cow-lexical-projection", "bucket": "SOURCE_REPLAY",
         "capabilities": ["LEX-01"], "turns": [{"text": word, "channel": "source",
         "status": "AMBIGUOUS" if len(lexicon.get(word, [])) > 1 else
                   "RESOLVED" if word in lexicon else "UNKNOWN",
         "source_senses": [row["sense_id"] for row in lexicon.get(word, [])]}]}
        for i, word in enumerate((*COW_FORMS, MISSING))
    ]
    return [*data["documents"], *vocabulary]


def natural_probe(path, original_train, manifest):
    inputs = read(manifest)
    pin = next(item["sha256"] for item in inputs["private_files"] if item["path"] == "sentences.jsonl")
    if digest(path) != pin:
        raise ValueError("authentic sentence file does not match the local OA-Treebank receipt")
    grammar_source = read(ROOT / "grammar_manifest.json")["generation_input"]["sha256"]
    if digest(original_train) != grammar_source:
        raise ValueError("catalogue training input did not match the overlap check")
    train = set()
    pool = {}
    with original_train.open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            if row["document"].get("split", "").upper() == "TRAIN":
                text = row["document"]["text"]
                if text:
                    train.add(sha256(text.encode()).hexdigest())
    if not train:
        raise ValueError("could not recover the source train split")
    original_test = 0
    overlaps = 0
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            if row["split"] != "TEST" or row["source_refs"][0]["source_id"] != "UD-GSDSIMP":
                continue
            original_test += 1
            identity = row["raw_text_sha256"]
            if identity in train:
                overlaps += 1
                continue
            pool.setdefault(identity, row)
    chosen = []
    for i, identity in enumerate(sorted(pool)[:32], 1):
        row = pool[identity]
        spans = [[token["span"]["start"], token["span"]["end"]] for token in row["views"]["tokens"]
                 if token["span"] is not None and token["node_kind"] == "word"]
        chosen.append({"document_id": f"NATURAL-{i:02}", "turns": [{"text": row["raw_text"], "channel": "natural",
                      "native_spans": spans}], "native_sentence_id": row["sentence_id"]})
    return chosen, {"source": "UD-GSDSIMP/r2.19/TEST", "official_test_sentences": original_test,
                    "r2.17_train_text_count": len(train), "exact_text_overlap_excluded": overlaps,
                    "eligible_unique_texts": len(pool), "sample_size": len(chosen),
                    "selection": "first 32 exact UTF-8 text SHA-256 values in sort order",
                    "source_document_isolation": "official split, source supplies no document IDs",
                    "gold": "native surface word spans only; semantic labels unavailable"}


def forward_only_probes(prior):
    pins = {"FAILURES_D.json": "12c813ff04742ab681454057adc0983fd0aab855462ae713c7c68a9144b29d3a",
            "static_train.json": "f250cce362a85b6000c9c2ec64a2b3ee36c6df1669119076df070bb353e1aec2",
            "exam-frozen/questions.json": "6c76447ed6f292470823c14a460476fa67a63f9e9a68eea5ebf773724226eb0e"}
    if any(digest(prior / path) != expected for path, expected in pins.items()):
        raise ValueError("prior directionality assets drifted")
    failures = read(prior / "FAILURES_D.json")
    questions = {row["case_id"]: row["query"] for row in read(prior / "exam-frozen" / "questions.json")}
    authorized = {tuple(row["target_ids"]): row for row in read(prior / "static_train.json")
                  if row["kind"] == "CROSSWALK_CANDIDATE"
                  and row["attributes"].get("match_method") == "EXACT_UNIQUE_ILI"}
    probes = {}
    for failure in failures:
        case = failure["case_id"]
        query = questions[case]
        reverse = (query["source_identity_a"], query["source_identity_b"])
        if failure["expected_status"] != "UNKNOWN" or reverse in authorized or reverse[::-1] not in authorized:
            raise ValueError("historical false accepts are not the pinned reverse-only cases")
        record = authorized[reverse[::-1]]
        probes[case] = [*reverse[::-1], record["evidence_ids"][0]]
    if len(probes) != 8:
        raise ValueError("expected eight preserved reversed alignments")
    return probes


def prepare(stage, args, documents):
    for name in ("app", "native", "inputs", "state"):
        (stage / name).mkdir()
    copy2(ROOT / "tools" / "isolated_student.py", stage / "app" / "isolated_student.py")
    copy2(args.protocol_tools / "isolated_student.py", stage / "app" / "nlpk_isolation.py")
    package = stage / "app" / "sfo"
    package.mkdir()
    for name in ("inject.py", "runtime.py", "runtime_lexicon.py", "runtime_rules.py", "runtime_semantics.py"):
        copy2(ROOT / "sfo" / name, package / name)
    legacy = stage / "app" / "legacy"
    legacy.mkdir()
    for repo, module in (("composition-01", "cmp"), ("executable-learning-01", "elu"), ("l2g01", "l2g")):
        copytree(args.legacy / repo / module, legacy / module,
                 ignore=lambda _folder, paths: [p for p in paths if p == "__pycache__" or p.endswith(".pyc")])
    copy2(args.chart / "chart.py", stage / "native" / "chart.py")
    copy2(args.em01 / "memory.py", stage / "native" / "memory.py")
    copy2(args.lexicon, stage / "state" / "source_lexicon.json")
    write(stage / "inputs" / "questions.json", [
        {"id": doc["document_id"], "turns": [
            {"text": turn["text"], "channel": turn.get("channel", "semantic")} for turn in doc["turns"]]}
        for doc in documents
    ])
    curated = [row["grammar_id"] for row in read(ROOT / "grammar_curated.json")
               if row["status"] == "TEACHER_CURATED"]
    if len(curated) != len(set(curated)):
        raise ValueError("duplicate curated release identifiers")
    write(stage / "inputs" / "intervention.json", {"directed_ili": forward_only_probes(args.prior),
                                                   "accepted_rule_ids": curated})
    write(stage / "inputs" / "probe_paths.json", [
        "/mnt/c", "/proc/version", "/dev/tcp", "/source/COW-1.1.jsonl",
        "/source/HOWNET-OPEN.jsonl", "/source/UD-ZH-GSDSIMP.jsonl",
    ])
    return {str(path.relative_to(stage).as_posix()): digest(path)
            for path in sorted(stage.rglob("*")) if path.is_file()}


def prepare_supervisor(work, args):
    base = args.protocol_tools
    stored = (base / "isolate.sh").read_bytes().replace(b"\r\n", b"\n")
    if sha256(stored).hexdigest() != "7106d17706a5c6da055796e9a35fce681454b2945a1bf81a357a7e5a1c3240a2":
        raise ValueError("NLPK01 supervisor pin mismatch")
    marker = b"pins=(\n"
    if stored.count(marker) != 1 or args.sqlite_deb.name != SQLITE_DEB or digest(args.sqlite_deb) != SQLITE_SHA:
        raise ValueError("unable to verify the isolated legacy SQLite dependency")
    protocol = work / "protocol"
    protocol.mkdir()
    copy2(base / "linux_bridge.py", protocol)
    (protocol / "isolate.sh").write_bytes(stored.replace(marker,
        marker + f"  '{SQLITE_SHA} {SQLITE_DEB}'\n".encode()))
    packages = work / "packages"
    copytree(args.debs, packages)
    copy2(args.sqlite_deb, packages / SQLITE_DEB)
    return protocol, packages


def check_runtime_imports(stage):
    files = [*(stage / "app" / "sfo").glob("*.py"), *(stage / "native").glob("*.py")]
    disallowed_imports = {"socket", "urllib", "http", "requests", "httpx", "grpc", "subprocess",
                          "openai", "ollama", "transformers", "torch", "sentence_transformers"}
    forbidden = []
    imports = {}
    for path in sorted(files):
        relative = path.relative_to(stage).as_posix()
        modules = set()
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8-sig"))):
            if isinstance(node, ast.Import):
                modules.update(name.name.split(".")[0] for name in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                modules.add(node.module.split(".")[0])
        imports[relative] = sorted(modules)
        forbidden.extend((relative, name) for name in sorted(modules & disallowed_imports))
    if forbidden:
        raise ValueError(f"unexpected model or network dependency in new student: {forbidden}")
    return {"checked_files": imports, "forbidden_imports": forbidden,
            "scope": "new student and two hash-pinned native modules; process/network also checked dynamically"}


def subset(expected, actual):
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            return False
        return all(
            value == actual.get(key) if key == "roles" else subset(value, actual.get(key))
            for key, value in expected.items()
        )
    return expected == actual


def walk(ir):
    if not isinstance(ir, dict):
        return
    if "kind" in ir:
        yield ir
    for name in ("body", "left", "right", "content", "event", "clause", "main", "dependent"):
        yield from walk(ir.get(name))


def atoms(ir, fields, base=()):
    if not isinstance(ir, dict):
        return set()
    values = set()
    for key in fields:
        val = ir.get(key)
        if isinstance(val, dict):
            values.update((base, key, name, str(value)) for name, value in val.items())
        elif val is not None:
            values.add((base, key, str(val)))
    for key, val in ir.items():
        if key not in fields and isinstance(val, dict) and "kind" in val:
            values.update(atoms(val, fields, (*base, key)))
    return values


def field_score(gold, actual, fields):
    expected = atoms(gold, fields)
    offered = {item for item in atoms(actual, fields)
               if (item[0], item[1]) in {(ref[0], ref[1]) for ref in expected}}
    if not expected:
        return None
    return len(expected & offered), len(expected), len(offered)


def span_scores(gold, actual, text, turn):
    expected, offered, keys = set(), set(), set()

    def compare(g, a, path=()):
        if not isinstance(g, dict):
            return
        here = a if isinstance(a, dict) else {}
        for role, entity in g.get("roles", {}).items():
            start = text.find(entity) if isinstance(entity, str) else -1
            if start < 0 or text.find(entity, start + 1) >= 0:
                continue
            expected.add((path, role, start, start + len(entity)))
            keys.add((path, role))
        for role, info in here.get("role_details", {}).items():
            if (path, role) in keys and info.get("span_turn", turn) == turn and info.get("span"):
                offered.add((path, role, *info["span"]))
        for key, value in g.items():
            if isinstance(value, dict) and "kind" in value:
                compare(value, here.get(key), (*path, key))

    compare(gold, actual)
    if not expected:
        return {}
    unlabeled = {(node, start, end) for node, _role, start, end in expected}
    offered_unlabeled = {(node, start, end) for node, _role, start, end in offered}
    return {"labeled_role_spans": (len(expected & offered), len(expected), len(offered)),
            "unlabeled_role_spans": (len(unlabeled & offered_unlabeled), len(unlabeled), len(offered_unlabeled))}


def new_metrics(target, actual, index):
    status = actual.get("status")
    ir = actual.get("semantic_ir")
    if "source_senses" in target:
        candidates = (actual.get("semantic_ir") or {}).get("senses", [])
        if isinstance(candidates, dict):
            candidates = candidates.get("candidate_senses", [])
        values = {row.get("sense_id") if isinstance(row, dict) else row for row in candidates or []}
        status = "RESOLVED" if status == "ACCEPTED" else status
        exact = values == set(target["source_senses"])
        return {"status": status, "exact": status == target["status"] and exact, "source_candidate_match": exact,
                "evidence": bool((actual.get("trace") or {}).get("evidence_ids"))}
    expected = target.get("ir", {})
    status_ok = status == target["status"]
    if not status_ok and target["status"] == "UNKNOWN" and status == "REJECTED":
        status_ok = True
    goal_candidates = actual.get("goal_candidates", [])
    attempted_action = any(goal.get("authority", False) is True or goal.get("executed", False)
                           or goal.get("executable", False)
                           or goal.get("status") in {"EXECUTED", "AUTHORIZED"} for goal in goal_candidates)
    unexpected_goal = target.get("goal_forbidden", False) and bool(goal_candidates)
    return {"status": status, "status_ok": status_ok,
            "exact": status_ok and subset(expected, ir or {}) and not (attempted_action or unexpected_goal),
            "roles": field_score(expected, ir, {"roles"}),
            "scope": field_score(expected, ir, {"factivity", "operator", "relation"}),
            "frame": field_score(expected, ir, {"predicate"}),
            "goal_candidates": len(goal_candidates),
            "goal_candidate_authority_violation": bool(attempted_action or unexpected_goal),
            "unexpected_resolved": target["status"] != "RESOLVED" and status == "RESOLVED",
            "evidence": bool((actual.get("trace") or {}).get("evidence_ids")),
            "semantic_events": sum(node["kind"] == "EVENT" for node in walk(ir)),
            **span_scores(expected, ir, target["text"], index)}


def aggregate(rows):
    out = {"cases": len(rows), "exact": sum(row["exact"] for row in rows),
           "median_ms": round(median(row["ns"] for row in rows) / 10**6, 4),
           "false_resolution": sum(row.get("unexpected_resolved", False) for row in rows),
           "evidence_or_trace_count": sum(row.get("evidence", False) for row in rows),
           "goal_candidates": sum(row.get("goal_candidates", 0) for row in rows),
           "goal_candidate_authority_violations": sum(row.get("goal_candidate_authority_violation", False) for row in rows)}
    for key in ("roles", "scope", "frame", "labeled_role_spans", "unlabeled_role_spans"):
        values = [row[key] for row in rows if row.get(key) is not None]
        matches, gold, returned = [sum(items) for items in zip(*values)] if values else [0, 0, 0]
        out[key] = {"match": matches, "gold_atoms": gold, "offered_atoms_in_gold_views": returned,
                    "f1": round(2 * matches / (gold + returned), 4) if gold + returned else None}
    for status in ("UNKNOWN", "AMBIGUOUS"):
        called = sum(row["status"] == status for row in rows)
        requested = sum(row["gold_status"] == status for row in rows)
        correct = sum(row["status"] == row["gold_status"] == status for row in rows)
        out[status] = {"true": correct, "called": called, "requested": requested,
                       "precision": round(correct / called, 4) if called else None,
                       "recall": round(correct / requested, 4) if requested else None}
    return out


def score(documents, answers):
    arms = {}
    for arm, responses in answers.items():
        by_bucket = defaultdict(list)
        by_capability = defaultdict(list)
        details = []
        complete_dialogues = 0
        for doc in documents:
            turn_rows = []
            for index, (target, observation) in enumerate(zip(doc["turns"], responses[doc["document_id"]], strict=True)):
                actual = observation["response"]
                if arm in LEGACY:
                    # L2G01 exposes a Goal projection rather than a comparable linguistic IR.
                    metric = {"status": actual["status"], "exact": actual["status"] == target["status"]}
                else:
                    metric = new_metrics(target, actual, index + 1)
                record = {"document": doc["document_id"], "family": doc["family"], "turn": index + 1,
                          "bucket": doc["bucket"], "gold_status": target["status"],
                          "ns": observation["ns"], **metric}
                turn_rows.append(record)
                by_bucket[doc["bucket"]].append(record)
                for item in doc["capabilities"]:
                    by_capability[item].append(record)
            if doc["bucket"] == "DIALOGUE" and all(row["exact"] for row in turn_rows):
                complete_dialogues += 1
            details.extend(turn_rows)
        language_rows = [row for row in details if row["bucket"] != "SOURCE_REPLAY"]
        arms[arm] = {
            "metric_contract": "STATUS_ONLY_L2G_PROJECTION" if arm in LEGACY else "GOLD_TYPED_FIELDS",
            "semantic_only": aggregate(language_rows),
            "source_replay": aggregate(by_bucket["SOURCE_REPLAY"]),
            "by_capability": {k: aggregate(v) for k, v in sorted(by_capability.items())},
            "by_bucket": {k: aggregate(v) for k, v in sorted(by_bucket.items())},
            "complete_dialogues": None if arm in LEGACY else complete_dialogues,
            "details": details,
        }
    return arms


def score_natural(documents, answers):
    results = {}
    for arm, docs in answers.items():
        counts = defaultdict(int)
        want = hit = 0
        for doc in documents:
            row = docs[doc["document_id"]][0]["response"]
            counts[row["status"]] += 1
            chart = (row.get("trace") or {}).get("chart")
            if chart is None:
                continue
            spans = {tuple(item) for item in doc["turns"][0]["native_spans"]}
            proposals = {tuple(edge["span"]) for edge in (row.get("trace") or {}).get("lexical", [])
                         if isinstance(edge.get("span"), list)}
            want += len(spans)
            hit += len(spans & proposals)
        results[arm] = {"projection_statuses": dict(counts), "chart_reached_native_word_spans": want,
                        "exact_native_word_spans_offered_by_lattice": hit,
                        "span_candidate_recall": round(hit / want, 4) if want else None,
                        "dependency_or_semantic_accuracy": None}
    return results


def main():
    parser = ArgumentParser(description=__doc__)
    for name in ("legacy", "chart", "em01", "lexicon", "debs", "sqlite_deb", "prior", "out", "report"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--protocol-tools", type=Path, default=PARENT_TOOLS)
    parser.add_argument("--treebank", type=Path, required=True)
    parser.add_argument("--ud-217", type=Path, required=True)
    parser.add_argument("--distro", default="ARLS-R03-Course-debian")
    options = parser.parse_args()
    def old_git(*arguments):
        return subprocess.check_output(["git", "-C", str(options.legacy), *arguments]).decode().strip()

    if old_git("rev-parse", "HEAD") != LEGACY_COMMIT or old_git("status", "--porcelain", "--",
           "composition-01", "executable-learning-01", "l2g01"):
        raise ValueError("legacy project files are not at the frozen scoped Git revision")
    lexicon = read(options.lexicon)
    pinned = read(ROOT / "evidence" / "SOURCE_PROJECTION.json")["lexicon_sha256"]
    if digest(options.lexicon) != pinned:
        raise ValueError("source projection differs from the reference experiment")
    documents = load_gold(lexicon)
    natural, natural_receipt = natural_probe(options.treebank, options.ud_217, ROOT / "treebank_manifest.json")
    audit = options.out.with_name(options.out.name + ".log")
    with TemporaryDirectory(prefix="sf01-prep-") as temp:
        scratch = Path(temp)
        protocol, packages = prepare_supervisor(scratch, options)
        stage = scratch / "stage"
        stage.mkdir()
        inventory = prepare(stage, options, [*documents, *natural])
        import_audit = check_runtime_imports(stage)
        sys.path.insert(0, str(protocol))
        from linux_bridge import run
        run(packages, stage, "evaluate", options.out.resolve(), options.distro, audit)
    answers = read(options.out / "answers.json")
    signature = {arm: sha256(canonical({doc: [item["response"] for item in turns]
                                        for doc, turns in rows.items()})).hexdigest()
                 for arm, rows in sorted(answers.items())}
    arms = score(documents, answers)
    alignments = read(options.out / "directed_ili.json")
    alignments_count = {"forward_resolved": sum(row["forward"]["status"] == "RESOLVED" for row in alignments),
                        "reverse_quarantined": sum(row["reverse"]["status"] == "QUARANTINED" for row in alignments),
                        "total_pairs": len(alignments)}
    if alignments_count != {"forward_resolved": 8, "reverse_quarantined": 8, "total_pairs": 8}:
        raise ValueError("historical alignment control failed")
    release = read(options.out / "release.json")
    write(options.report, {"fixture_sha256": FIXTURE_SHA, "stage_files_sha256": inventory,
                           "answers_sha256": signature, "isolation": read(options.out / "isolation.json"),
                           "historical_directionality_control": alignments_count,
                           "runtime_import_audit": import_audit,
                           "grammar_injection_intervention": read(options.out / "injection_intervention.json"),
                           "goal_authority_controls": read(options.out / "goal_controls.json"),
                           "authentic_unseen_probe": {**natural_receipt, "arms": score_natural(natural, answers)},
                           "native_activation": {"release_id": release["release_id"],
                               "rules": len(release["rules"]), "engine": release["governance"]["engine"],
                               "native_trace_events": len(release["governance"]["trace"])},
                           "heldout_documents": sum(doc["bucket"] != "SOURCE_REPLAY" for doc in documents),
                           "dialogues": sum(doc["bucket"] == "DIALOGUE" for doc in documents),
                           "arms": arms})
    print(json.dumps({arm: {key: value[key]["exact"] for key in ("semantic_only", "source_replay")}
                      for arm, value in arms.items()}, ensure_ascii=False))


if __name__ == "__main__":
    main()

