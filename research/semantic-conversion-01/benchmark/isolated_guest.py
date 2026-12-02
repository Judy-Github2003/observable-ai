"""Run staged questions alone under the inherited OS and Python containment.

Codex, 2026-12-02. Host preparation, manifest comparison and scoring live outside.
"""
from collections import Counter
import json
from pathlib import Path
import sys

sys.path.insert(0, "/app")
from nlpk_isolation import enforce, prove_isolation
from run import run


def main():
    questions = Path("/inputs/questions.json")
    config = json.loads(Path("/inputs/intervention.json").read_bytes())
    present = {f.name for f in questions.parent.iterdir()}
    if present != {"questions.json", "intervention.json", "probe_paths.json"} or sys.argv[1] != "evaluate":
        raise ValueError("unexpected bundled inputs")
    isolation = prove_isolation(["/mnt/c", "/proc/version", "/source", "/gold", sys.argv[2]])
    audit = Counter()
    enforce(audit)
    parent = Path("/state/release.sqlite")
    overlay = Path("/state/source_contracts.sqlite")
    results = run(Path("/app"), parent if parent.is_file() else None, questions,
                  Path("/out/answers.jsonl"), config["arm"], config["budget"],
                  disabled=config["disabled"], overlay=overlay if overlay.is_file() else None,
                  count=config.get("count"))
    if any(name.startswith("blocked_runtime_") for name in audit):
        raise RuntimeError("unexpected provider, file or process attempted")
    receipt = {"operating_system": isolation, "audit": dict(audit), "results": results,
               "staged_gold": 0, "raw_source_files": 0, "named_model_calls": 0}
    Path("/out/isolation.json").write_text(json.dumps(receipt, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
