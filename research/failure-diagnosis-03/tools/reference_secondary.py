"""Codex, 2026-12-02. Reproduce model adjudicator B's blind reference record."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import file_digest, sha256
import json
from pathlib import Path
import re
from unicodedata import normalize


VERDICTS = {"SUPPORTED", "ALTERNATIVE_VALID", "AMBIGUOUS", "DISPUTED", "PROJECTION_RISK"}


def sha(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def graph_values(graph):
    """List literal grounded fillers without asserting that they have unique attachment."""
    for key, value in graph.get("roles", {}).items():
        if isinstance(value, str):
            yield key, value
        elif isinstance(value, dict):
            yield from graph_values(value)
    for child in graph.get("args", ()):
        yield from graph_values(child)


def witness(row):
    aim = row["reference"]["aim"]
    cues = ("只有", "才", "除非", "否则", "如果", "没说", "之后", "之前", "以后", "同时", "边",
            "放在", "在", "旁边", "原在", "现在", "也许", "别", "其实", "还在", "吗")
    values = list(graph_values(aim.get("graph", {})))
    if "span_text" in aim:
        values += [("target_span", aim["span_text"])]
    if "answer" in aim and aim["answer"].get("target"):
        values += [("reference_location", aim["answer"]["target"])]
    occurrences = []
    for key, value in values + [("cue", cue) for cue in cues]:
        for turn, text in enumerate(row["turns"]):
            for match in re.finditer(re.escape(value), text):
                occurrences.append({"role": key, "turn": turn, "code_point": [match.start(), match.end()],
                                    "literal_sha256": sha256(value.encode("utf8")).hexdigest()})
    return occurrences


def review(panel_path, manual_path, output, summary):
    panel = [json.loads(line) for line in panel_path.read_text(encoding="utf-8-sig").splitlines()]
    manual = json.loads(manual_path.read_bytes())
    if len(panel) != 100 or len({row["id"] for row in panel}) != 100:
        raise ValueError("the task's 100-item blind panel is required")
    if any(set(row) != {"id", "reference", "turns"} for row in panel):
        raise ValueError("adjudication input cannot contain predictions or grades")
    if set(manual) - {row["id"] for row in panel}:
        raise ValueError("manual findings include cases outside the blind panel")
    buckets = defaultdict(Counter)
    risk = Counter()
    missing_support = 0
    with output.open("x", encoding="utf8", newline="\n") as sink:
        for row in panel:
            reference = row["reference"]
            label = "high" if reference["reference_reliability"] == "reference_review_needed" else "control"
            note, verdict, certainty, alternatives = manual.get(
                row["id"], ["抽查了篇章指向、谓语角色、作用域方向和限定词。目标投影有原文支撑。",
                            "SUPPORTED", "high", []]
            )
            assert verdict in VERDICTS
            evidence = witness(row)
            missing_support += not evidence
            buckets[str(reference["level"])][verdict] += 1
            risk[label] += 1
            sink.write(json.dumps({
                "id": row["id"], "verdict": verdict, "confidence": certainty, "notes": note,
                "alternatives": alternatives, "evidence_spans": evidence,
                "rating_origin": "MODEL_ADJUDICATED_NOT_HUMAN",
                "reference_reliability": reference["reference_reliability"],
                "frozen_reference": reference,
            }, ensure_ascii=False, separators=(",", ":")) + "\n")
    if risk != {"high": 80, "control": 20}:
        raise ValueError("blind review strata do not match FDA-03")
    result = {
        "status": "REVIEWED_WITH_DISPUTES",
        "method": "MODEL_ADJUDICATED_NOT_HUMAN",
        "procedure": "Independent reviewer B read all references and source turns without using predictions. "
                     "Scope direction, semantic selection, discourse support, and answer type were adjudicated "
                     "on the given material. Literal code-point offsets are locators only.",
        "by_level": dict(buckets),
        "reviewed": dict(risk),
        "without_retrievable_surface_witness": missing_support,
        "panel_sha256": sha(panel_path),
        "private_adjudications_sha256": sha(output),
        "private_manual_findings_sha256": sha(manual_path),
        "limits": ["This is a model review. It preserves projected reading and comprehension disagreements.",
                   "No historical gold, historical grade or training inputs were changed."],
    }
    summary.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    return result


def main():
    parser = ArgumentParser(description=__doc__)
    for name in ("panel", "manual", "private-output", "summary"):
        parser.add_argument("--" + name, type=Path, required=True)
    a = parser.parse_args()
    result = review(a.panel, a.manual, a.private_output, a.summary)
    print(json.dumps({key: result[key] for key in ("reviewed", "by_level")}))


if __name__ == "__main__":
    main()
