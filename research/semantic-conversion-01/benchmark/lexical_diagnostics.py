"""Compare autonomous MiCLS views to known-target diagnostics, preserving custody.

Codex, 2026-12-02. No gold identity is handed to the student at either stage.
"""
from argparse import ArgumentParser
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys
from time import perf_counter

from freeze import digest, file_sha, read_lines


MODULE = Path(__file__).resolve().parents[1]


def compact(text):
    return "".join(text.split()).replace(",", "，").replace("?", "？")


def benchmark(directory, overlay, output):
    sys.path.insert(0, str(MODULE))
    from scv2.engine import Engine
    engine = Engine(overlay=overlay)
    started = perf_counter()
    counters = defaultdict(Counter)
    evidence_hashes = {}
    for scope in ("main", "extended"):
        for split in ("dev", "holdout"):
            key = f"{scope}_{split}"
            inputs = directory / f"{key}.input.jsonl"
            refs = directory / f"{key}.reference.jsonl"
            evidence_hashes[key] = {"input_sha256": file_sha(inputs), "references_sha256": file_sha(refs)}
            records = {row["id"]: row["turns"][0] for row in read_lines(inputs) if row["group"] == "lexical_wsd"}
            for row in read_lines(refs):
                ref = row["reference"]
                if ref["mode"] != "wsd":
                    continue
                counts = counters[key]
                raw = records[row["id"]]
                word, lo, hi = ref["target"]
                low = len(compact(raw[:lo]))
                high = low + len(compact(raw[lo:hi]))
                text = compact(raw)
                allowed = {digest(definition) for definition in ref["positive"]}
                automatic = [view for view in engine.lexical_views(text) if list(view["span"]) == [low, high]]
                informed = engine.sources.contextual_senses(text, low, high)
                counts["units"] += 1
                counts["valid_target_alignment"] += text[low:high] == compact(word)
                for mode, predictions in (("raw_lexical_view", automatic), ("provided_target_span_only", [informed])):
                    alternatives = [candidate for view in predictions for candidate in view["candidates"]]
                    chosen = [view["selection"] for view in predictions if view.get("selection")]
                    counts[mode + "_coverage"] += bool(alternatives)
                    counts[mode + "_candidate_recall"] += any(item["sense"] in allowed for item in alternatives)
                    counts[mode + "_resolutions"] += bool(chosen)
                    counts[mode + "_correct"] += any(item["sense"] in allowed for item in chosen)
    result = {"source": "MiCLS", "scope": "lexical mechanism only; engine.lexical_views receives raw text",
              "informing": "Separate target-known contract invocation receives input text and target offsets, never sense ID.",
              "route_independent": True, "runs": {k: dict(v) for k, v in counters.items()},
              "pinned_input_refs": evidence_hashes, "overlay_sha256": file_sha(overlay),
              "seconds": round(perf_counter() - started, 4)}
    with output.open("x", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
    return result


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--overlay", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    result = benchmark(args.directory, args.overlay, args.out)
    print(json.dumps(result["runs"], ensure_ascii=False))


if __name__ == "__main__":
    main()
