"""Freeze independent natural-language benchmark inputs and evaluator-only references.

Codex, 2026-12-02. Build inputs on the host. Never mount their labels in the student.
"""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import file_digest, sha256
from pathlib import Path
import csv
import json
import re
import sqlite3
import unicodedata
import xml.etree.ElementTree as ET
from zipfile import ZipFile

from controlled import controlled_cases


QUOTAS = {
    "lexical_wsd": (1400, 600), "syntax_construction": (1400, 600),
    "predicate_roles": (1400, 600), "complex_logic": (1400, 600),
    "discourse": (700, 300), "dialogue_sessions": (700, 300),
}
SPLITS = ("dev", "holdout")


def clean(text):
    return "".join(unicodedata.normalize("NFKC", text).casefold().split())


def fold(text):
    return "".join(char for char in clean(text) if unicodedata.category(char)[:1] != "P")


def digest(text):
    return sha256(text.encode("utf-8")).hexdigest()


def file_sha(path):
    with path.open("rb") as handle:
        return file_digest(handle, "sha256").hexdigest()


def read_lines(path):
    with path.open(encoding="utf-8-sig") as handle:
        for line in handle:
            if line.strip():
                yield json.loads(line)


def dump(path, rows):
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def case(group, split, source, key, turns, gold, *, cluster=None, origin="NATIVE", stratum=None):
    return {"id": "SCV2:" + digest(f"{group}:{source}:{key}")[:24], "group": group, "split": split,
            "source": source, "native_id": key, "cluster": cluster or key, "turns": turns,
            "origin": origin, "reference": gold, "stratum": stratum or source}


def source_files(base):
    """File paths come from retained parent manifests and are hashed into this split."""
    sr = base / "semantic-resource-02/private/downloads"
    return {
        "sr": sr,
        "gcdt": next((sr / "GCDT/extracted").iterdir()),
        "gsdsimp": base / "nlp-foundation-01/raw/ud-gsdsimp-r2.17",
        "risawoz": base / "semantic-content-02/private/extra-sources/RISAWOZ/task1-data-NLU.zip",
        "prior": base / "semantic-content-02/private/release.sqlite",
        "frozen_exam": base / "semantic-content-02/private/final-offline/stage/inputs/questions.json",
    }


class CandidatePool:
    def __init__(self, paths):
        self.paths = paths
        self.hashes = {}
        self.training = defaultdict(set)
        self.active_sha = set()
        self.active_fold = set()
        self.historical = set()
        self.rejections = Counter()
        self.cases = []

    def register(self, path):
        path = Path(path)
        if str(path) not in self.hashes:
            self.hashes[str(path)] = file_sha(path)
        return path

    def load_prior_overlap(self):
        """Read verified parent read-only. Compare bodies plus normalized source training."""
        db = self.paths["prior"]
        # The isolated learner never needs to receive this parent DB for benchmark custody.
        sql = """SELECT query,body,kind FROM knowledge WHERE kind IN
                 ('WSD_CONTEXT_OBSERVATION','PREDICATE_OCCURRENCE','DISCOURSE_EDU',
                  'DIALOGUE_ACT','DIALOGUE_STATE_UPDATE','EVENT_INSTANCE',
                  'SENTENCE_SEMANTIC_VIEW')"""
        with sqlite3.connect(db.as_uri() + "?mode=ro", uri=True) as conn:
            for query, body, kind in conn.execute(sql):
                raw = json.loads(body)
                payload = raw["semantic_payload"]
                if not isinstance(payload, dict):
                    raise ValueError("parent semantic_payload is not a dictionary")
                for key in ("text_sha256", "document_text_sha256", "utterance_sha256", "context_sha256",
                            "exact_text_sha256"):
                    if isinstance(payload.get(key), str):
                        self.active_sha.add(payload[key])
                for key in ("source_text", "text", "sentence", "context"):
                    if isinstance(payload.get(key), str) and payload[key]:
                        self.active_fold.add(fold(payload[key]))
                if kind == "SENTENCE_SEMANTIC_VIEW" and query:
                    self.active_fold.add(fold(query))
        old = self.paths["frozen_exam"]
        if old.is_file():
            for row in json.loads(self.register(old).read_text(encoding="utf-8-sig")):
                self.historical.update(fold(text) for text in row["turns"])

    def add(self, row):
        turns = row["turns"]
        if not all(isinstance(text, str) and fold(text) for text in turns):
            self.rejections[(row["source"], "blank")] += 1
            return
        text_keys = [fold(text) for text in turns]
        if len(turns) == 1 and (
            text_keys[0] in self.active_fold or digest(turns[0]) in self.active_sha
            or text_keys[0] in self.historical or text_keys[0] in self.training[row["source"]]
        ):
            self.rejections[(row["source"], "seen_text")] += 1
            return
        sequence = "␞".join(text_keys)
        if len(turns) > 1 and sequence in self.training[row["source"]]:
            self.rejections[(row["source"], "seen_session")] += 1
            return
        self.cases.append(row)

    def add_micls(self):
        base = self.paths["sr"] / "MICLS"
        for upstream, split in (("train", None), ("val", "dev"), ("test", "holdout")):
            cases = defaultdict(list)
            with self.register(base / f"{upstream}.tsv").open(encoding="utf-8-sig") as handle:
                for word, context, definition, formation, first, second, label in (
                    r for r in csv.reader(handle, delimiter="\t") if len(r) == 7 and r[-1] in {"0", "1"}
                ):
                    matches = list(re.finditer("#" + re.escape(word) + "#", context))
                    if len(matches) != 1:
                        self.rejections[("MICLS", "no_unique_target")] += 1
                        continue
                    target = matches[0]
                    text = context.replace("#", "")
                    if split is None:
                        self.training["MICLS"].add(fold(text))
                        continue
                    start = len(context[:target.start()].replace("#", ""))
                    key = (word, text, start)
                    cases[key].append((definition, formation, first, second, int(label)))
            for (word, text, start), candidates in cases.items():
                if not any(item[-1] for item in candidates):
                    self.rejections[("MICLS", "missing_positive")] += 1
                    continue
                unit = digest(f"{word}:{text}:{start}")
                self.add(case("lexical_wsd", split, "MICLS", unit, [text],
                              {"mode": "wsd", "target": [word, start, start + len(word)],
                               "positive": sorted({r[0] for r in candidates if r[-1]}),
                               "native_candidates": sorted(set(candidates))}))

    def add_ud(self):
        sr = self.paths["sr"]
        trees = {"UD-GSDSimp": self.paths["gsdsimp"],
                 "UD-GSD": next((sr / "UD-CHINESE-GSD").glob("UD_Chinese-GSD-*")),
                 "UD-PUD": next((sr / "UD-CHINESE-PUD").glob("UD_Chinese-PUD-*"))}
        training = set()
        for base in trees.values():
            for path in sorted(base.glob("*-train.conllu")):
                training.update(fold(text) for _, _, text, _ in ud_records(self.register(path)))
        for source, base in trees.items():
            self.training[source].update(training)
            for upstream, split in (("dev", "dev"), ("test", "holdout")):
                for path in sorted(base.glob(f"*-{upstream}.conllu")):
                    for native_id, doc, text, words in ud_records(self.register(path)):
                        self.add(case("syntax_construction", split, source, native_id, [text],
                                      {"mode": "ud", "tokens": words}, cluster=f"{source}:{doc}"))

    def add_as_srl(self):
        base = self.paths["sr"] / "AS-SRL"
        for upstream, split in (("train", None), ("dev", "dev"), ("test", "holdout")):
            file = self.register(base / f"aishell_srl_{upstream}_data_audio.json")
            for row in read_lines(file):
                text = row["sentence"]
                if split is None:
                    self.training["AS-SRL"].add(fold(text))
                    continue
                if not row["srl"]:
                    continue
                self.add(case("predicate_roles", split, "AS-SRL", row["id"], [text],
                              {"mode": "as_srl", "frames": row["srl"]},
                              cluster=str(row["audio"]).replace("\\", "/").split("/")[-2]))

    def add_docfee(self):
        base = self.paths["sr"] / "DOCFEE/corpus"
        self.training["DOCFEE"].update(fold(row["content"]) for row in read_lines(self.register(base / "train.jsonl")))
        for i, row in enumerate(read_lines(self.register(base / "test.jsonl"))):
            if not row["events"]:
                continue
            text = row["content"]
            doc = str(row.get("doc_id") or i)
            self.add(case("predicate_roles", "holdout", "DOCFEE", f"{doc}:{i}", [text],
                          {"mode": "docfee", "events": row["events"]}, cluster="DOCFEE:" + doc))

    def add_gcdt(self):
        base = self.paths["gcdt"] / "data/rs3"
        for upstream, split in (("train", None), ("dev", "dev"), ("test", "holdout")):
            for path in sorted((base / upstream).glob("*.rs3")):
                try:
                    root = ET.parse(self.register(path)).getroot()
                except ET.ParseError:
                    self.rejections[("GCDT", "malformed_rs3_document")] += 1
                    continue
                nodes = [(item.get("id"), "".join(item.itertext()).strip(), item.get("relname"),
                          item.get("parent")) for item in root.findall("./body/segment")]
                if split is None:
                    self.training["GCDT"].update(fold(text) for _, text, _, _ in nodes)
                    continue
                for node, text, relation, parent in nodes:
                    if relation and parent:
                        self.add(case("discourse", split, "GCDT", f"{path.stem}:{node}", [text],
                                      {"mode": "rst_edu", "relation": relation, "parent": parent},
                                      cluster=path.stem))
                for prev, current in zip(nodes, nodes[1:]):
                    # EDU boundaries are annotated independently of any parse by this student.
                    text = prev[1] + current[1]
                    self.add(case("discourse", split, "GCDT", f"{path.stem}:{prev[0]}:{current[0]}", [text],
                                  {"mode": "rst_boundary", "boundary": len(prev[1])},
                                  cluster=path.stem))

    def add_crosswoz(self):
        base = self.paths["sr"] / "CROSSWOZ"
        training_turns = set()
        for upstream, split in (("train", None), ("val", "dev"), ("test", "holdout")):
            with ZipFile(self.register(base / f"{upstream}.json.zip")) as zip_file:
                rows = json.loads(zip_file.read(f"{upstream}.json"))
            for identifier, row in rows.items():
                turns = [m["content"].strip() for m in row["messages"] if m.get("content", "").strip()]
                messages = [m for m in row["messages"] if m.get("content", "").strip()]
                if split is None:
                    training_turns.update(fold(text) for text in turns)
                    self.training["CROSSWOZ"].add("␞".join(map(fold, turns)))
                    continue
                if len(turns) < 3:
                    continue
                novel = [i for i, text in enumerate(turns) if fold(text) not in training_turns
                         and fold(text) not in self.active_fold and digest(text) not in self.active_sha]
                if not novel:
                    self.rejections[("CROSSWOZ", "no_novel_turn")] += 1
                    continue
                refs = [{"role": items.get("role"), "acts": items.get("dialog_act"), "state": items.get("user_state")}
                        for items in messages]
                self.add(case("dialogue_sessions", split, "CROSSWOZ", identifier, turns,
                              {"mode": "native_dialogue", "turns": refs, "score_turns": novel},
                              origin="SOURCE_SIMULATED"))

    def dedup(self):
        pool = {}
        for row in sorted(self.cases, key=lambda x: (x["split"] != "holdout", x["source"], x["id"])):
            key = "␞".join(map(fold, row["turns"]))
            if key in pool:
                self.rejections[(row["source"], "available_split_duplicate")] += 1
                continue
            pool[key] = row
        return list(pool.values())


def ud_records(path):
    metadata, words = {}, []
    with path.open(encoding="utf-8-sig") as handle:
        for line in handle:
            line = line.rstrip("\r\n")
            if line.startswith("#") and " = " in line:
                key, value = line[2:].split(" = ", 1)
                metadata[key] = value
            elif line and not line.startswith("#"):
                cols = line.split("\t")
                if len(cols) == 10 and cols[0].isdigit():
                    words.append([int(cols[0]), cols[1], cols[3], int(cols[6]), cols[7]])
            elif not line and metadata and words:
                if metadata.get("text") and metadata.get("sent_id"):
                    native = metadata["sent_id"]
                    yield native, metadata.get("newdoc id", native.rsplit(":", 1)[0]), metadata["text"], words
                metadata, words = {}, []
        if words and metadata.get("text") and metadata.get("sent_id"):
            native = metadata["sent_id"]
            yield native, metadata.get("newdoc id", native.rsplit(":", 1)[0]), metadata["text"], words


def public_input(row):
    return {key: row[key] for key in ("id", "group", "turns")}


def evaluator_reference(row):
    return {key: row[key] for key in ("id", "group", "split", "source", "native_id", "cluster", "origin",
                                       "reference", "stratum")}


def split_inventory(project, out):
    inputs = source_files(project / "build")
    pool = CandidatePool(inputs)
    pool.load_prior_overlap()
    collectors = (pool.add_micls, pool.add_ud, pool.add_as_srl, pool.add_docfee, pool.add_gcdt, pool.add_crosswoz)
    for collect in collectors:
        collect()
    for row in controlled_cases(case):
        pool.add(row)
    eligible = pool.dedup()
    count = Counter()
    main = []
    # Keep source-native or source-simulated cases first, then use controlled challenges.
    for row in sorted(eligible, key=lambda x: (x["origin"] == "SYNTHETIC", x["id"])):
        key = row["group"], row["split"]
        limit = QUOTAS[key[0]][SPLITS.index(key[1])]
        if count[key] < limit:
            main.append(row)
            count[key] += 1
    out.mkdir(parents=True, exist_ok=False)
    manifest = {"version": "SCV2-EXAM-1", "target": 10000, "main_units": len(main),
                "candidate_units": len(eligible), "provenance": {}, "groups": {}, "raw_files": pool.hashes,
                "train_and_prior_exclusion_stats": {"active_text_digests": len(pool.active_sha),
                    "active_folded_texts": len(pool.active_fold), "historical_folded_texts": len(pool.historical),
                    "source_training_keys": {source: len(keys) for source, keys in sorted(pool.training.items())}},
                "discards": [{"source": s, "reason": r, "count": n}
                             for (s, r), n in sorted(pool.rejections.items())],
                "reproduction_note": "Metadata and SHA files travel publicly; inputs and references remain private.",
                "holdout_sealing": "UNSEALED_HOLDOUT_ON_HOST; student inputs and host references are separate files"}
    main_ids = {row["id"] for row in main}
    for scope, rows in (("main", main), ("extended", [row for row in eligible if row["id"] not in main_ids
                                                    and row["origin"] != "SYNTHETIC"])):
        for split in SPLITS:
            selected = sorted((row for row in rows if row["split"] == split), key=lambda row: row["id"])
            manifest["groups"][f"{scope}_{split}"] = {
                "units": len(selected), "turns": sum(len(r["turns"]) for r in selected),
                "groups": dict(Counter(r["group"] for r in selected)),
                "sources": dict(Counter(r["source"] for r in selected)),
                "origins": dict(Counter(r["origin"] for r in selected)),
                "reference_levels": dict(Counter(r["reference"]["mode"] for r in selected))}
            for tag, projection in (("input", public_input), ("reference", evaluator_reference)):
                path = out / f"{scope}_{split}.{tag}.jsonl"
                dump(path, map(projection, selected))
                manifest["groups"][f"{scope}_{split}"][tag + "_sha256"] = file_sha(path)
    (out / "split_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                                             encoding="utf-8")
    return {"main_units": manifest["main_units"], "groups": manifest["groups"],
            "discards": manifest["discards"]}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(split_inventory(args.project.resolve(), args.out.resolve()), ensure_ascii=False))


if __name__ == "__main__":
    main()
