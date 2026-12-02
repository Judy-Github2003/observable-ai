"""Codex, 2026-12-02: execute staged raw questions without access to test references."""
from collections import Counter
import json
from pathlib import Path
from types import SimpleNamespace
import sys

sys.path.insert(0, "/app")
from nlpk_isolation import enforce, prove_isolation
from run_candidate import digest, run


def main():
    questions = Path("/inputs/questions.json")
    config = json.loads(Path("/inputs/intervention.json").read_bytes())
    if set(x.name for x in questions.parent.iterdir()) != {"questions.json", "intervention.json", "probe_paths.json"}:
        raise ValueError("unexpected bundled inputs")
    if sys.argv[1] != "evaluate" or digest(questions) != config["dataset_sha256"]:
        raise ValueError("staged questions or mode drift")
    isolation = prove_isolation(["/mnt/c", "/proc/version", "/source", "/gold", sys.argv[2]])
    audit = Counter()
    enforce(audit)
    results = []
    context = Path("/state/compiled_context.json")
    if config["context_overlay_sha256"] and digest(context) != config["context_overlay_sha256"]:
        raise ValueError("compiled context drift")
    arms = ("baseline", "candidate") if config["engine"] == "both" else (config["engine"],)
    for engine in arms:
        stage_options = SimpleNamespace(
            legacy_module=Path("/app/legacy"), candidate_module=Path("/app"), engine=engine,
            source=Path("/state/release.sqlite"), overlay=Path("/state/source_contracts.sqlite"),
            context_overlay=context if engine == "candidate" and config["context_overlay_sha256"] else None,
            input=questions, output=Path(f"/out/{engine}.jsonl"), count=config["count"], start=0,
            diagnostic=config["diagnostic"] if engine == "candidate" else False, route=config["route"],
            beam=config["beam"] if engine == "candidate" else 16,
            display=config["display"] if engine == "candidate" else 12, budget=config["budget"], disable=[],
        )
        results.append(run(stage_options))
    if any(key.startswith("blocked_runtime_") for key in audit):
        raise RuntimeError("unexpected provider, file or process attempted")
    result = {"operating_system": isolation, "audit": dict(audit), "results": results,
              "staged_gold": 0, "raw_source_files": 0, "named_model_calls": 0}
    Path("/out/isolation.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
