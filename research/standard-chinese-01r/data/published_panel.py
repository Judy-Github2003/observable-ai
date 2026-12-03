# Codex 2026-12-03. Published-source panel and independent teaching-policy audit.
"""Recover a small, explicitly historical written-source supplement by source ID.

The publication text and UD annotations stay in the local assessment folder.
The labels here describe natural sentence completeness and teaching scope.
They were assigned independently of any student's prediction.
"""
from argparse import ArgumentParser
import hashlib
import json
from pathlib import Path


SOURCE = {
    "dev": "330a3b6341205cbd3a916c762a641a07bcb14ad132cff4140323fad03335bc52",
    "test": "e8d48a143dc7b1970b7c152dfd9c1f9a555a62a5e7b0acD706056e1e2bab8d56".lower(),
}
# ACCEPT indicates a complete, normatively clear basic written construction.
# UNRESOLVED covers licensed/complex narrative outside the primary teaching subset.
SELECTED = {
    "dev-s2": ("ACCEPT", "copular possession of property"),
    "dev-s18": ("UNRESOLVED", "compound noun and instrument PP"),
    "dev-s24": ("UNRESOLVED", "postposed numeral/classifier in an existential"),
    "dev-s33": ("ACCEPT", "explicit subject with independently licensed time and negation"),
    "dev-s68": ("UNRESOLVED", "nested topicalized complement and predicate category ambiguity"),
    "dev-s79": ("UNRESOLVED", "coordination under possessive attachment"),
    "dev-s99": ("ACCEPT", "copular identification with time and possessive qualifier"),
    "dev-s105": ("UNRESOLVED", "institutional passive/result construction"),
    "dev-s127": ("ACCEPT", "transitive written reporting with explicit question-free proposition"),
    "dev-s132": ("UNRESOLVED", "measurement nominal predication with decimal/units"),
    "dev-s139": ("UNRESOLVED", "object complement headed by 为"),
    "dev-s144": ("ACCEPT", "clear transitive clause with subject and object modifiers"),
    "test-s1": ("ACCEPT", "discourse connective followed by a complete transitive clause"),
    "test-s5": ("UNRESOLVED", "existential followed by historical clause with licensed ellipsis"),
    "test-s22": ("UNRESOLVED", "nested relative inside locative attachment plus passive"),
    "test-s34": ("UNRESOLVED", "measurement predication and coordinated ellipsis"),
    "test-s40": ("UNRESOLVED", "promise with an embedded complex predicate"),
    "test-s41": ("UNRESOLVED", "finite complement under belief with embedded relative"),
    "test-s47": ("UNRESOLVED", "second conjunct with licensed omission"),
    "test-s60": ("REJECT", "dangling 的 before comma, in an unattested surface completion"),
    "test-s65": ("ACCEPT", "attributive predication under reporting discourse connective"),
    "test-s66": ("UNRESOLVED", "paired coordination and relative nominal content"),
    "test-s68": ("UNRESOLVED", "quantitative nominal predicate"),
    "test-s98": ("UNRESOLVED", "independently complete but coordinated object"),
}
PROJECT_URL = "https://github.com/UniversalDependencies/UD_Chinese-GSDSimp/tree/r2.17"


def recover(source_dir):
    all_inputs = []
    all_references = []
    token_mismatches = []
    for split, expected in SOURCE.items():
        path = source_dir / f"zh_gsdsimp-ud-{split}.conllu"
        payload = path.read_bytes()
        if hashlib.sha256(payload).hexdigest() != expected:
            raise ValueError(f"Unexpected source digest for {path.name}")
        for block in payload.decode("utf-8").replace("\r\n", "\n").strip().split("\n\n"):
            rows = block.splitlines()
            case_id = next(row[12:] for row in rows if row.startswith("# sent_id = "))
            if case_id not in SELECTED:
                continue
            raw = next(row[9:] for row in rows if row.startswith("# text = "))
            words = [row.split("\t") for row in rows if row.split("\t")[0].isdigit()]
            tokens = [word[1] for word in words]
            normalized = "".join(tokens)
            if "".join(raw.split()) != normalized:
                token_mismatches.append(case_id)
                continue
            label, rationale = SELECTED[case_id]
            row_id = "historical-ud-" + case_id
            common = {"id": row_id, "partition": "historical_supplement", "stratum": "published_wiki",
                      "family": "published_written", "source": f"UD_Chinese-GSDSimp:r2.17:{case_id}"}
            all_inputs.append({**common, "text": raw, "tokens": tokens})
            all_references.append({**common, "expected": {"status": label},
                                   "pos": [word[3] for word in words],
                                   "native_review_status": "manual teaching-scope review; native UD POS auxiliary",
                                   "rationale": rationale})
    return all_inputs, all_references, token_mismatches


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    inputs, gold, excluded = recover(args.source)
    args.out.mkdir(parents=True, exist_ok=True)
    for name, rows in (("published.inputs.jsonl", inputs), ("published.reference.jsonl", gold)):
        (args.out / name).write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
                                     encoding="utf-8", newline="\n")
    receipt = {"source": PROJECT_URL, "author": "Peng Qi, Koichi Yasuoka, and source text contributors",
               "exact_files": SOURCE, "annotation_license": "CC BY-SA 4.0",
               "text_provenance": "underlying wiki text is a distinct rights layer; stored locally",
               "licence_url": "https://creativecommons.org/licenses/by-sa/4.0/",
               "count": len(inputs), "alignment_excluded_ids": excluded,
               "counts": {label: sum(row["expected"]["status"] == label for row in gold)
                          for label in ("ACCEPT", "REJECT", "UNRESOLVED")},
               "reused_historical_corpus": True, "counts_toward_sealed": False,
               "sha256": {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                          for path in args.out.glob("published.*.jsonl")}}
    (args.out / "PUBLISHED_SOURCE_RECEIPT.json").write_text(json.dumps(receipt,indent=2) + "\n",
                                                            encoding="utf-8", newline="\n")
    print(json.dumps(receipt))


if __name__ == "__main__":
    main()
