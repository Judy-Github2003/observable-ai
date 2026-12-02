"""Codex, 2026-12-02. Inventory inspected paths separately from observed executions."""
from argparse import ArgumentParser
import ast
from collections import Counter
from csv import DictWriter
import json
from pathlib import Path
import sys

from study_env import BUILD, HOME_DIR, locations

sys.path.insert(0, str(HOME_DIR))
from fda2.semantic import POINTS
from fda2.stream import sha256_file


MODULES = {
    "adapters": "failure-diagnosis-01", "scvc02": "semantic-conversion-02", "sl01": "semantic-learning-01",
    "sl02": "semantic-learning-02", "solver01": "semantic-solver-01", "solver02": "semantic-solver-02",
}

WORKFLOWS = (
    ("A", "worktree/research/semantic-content-02/sc02/store.py", "prepare", "legacy_static",
     "historical native data → normalized knowledge record", "historical transformation rows unavailable by occurrence"),
    ("A", "worktree/research/semantic-content-02/sc02/store.py", "activate", "legacy_static",
     "SC02 source DB → release transaction", "historical batches are pinned, original production writes not replayed"),
    ("A", "worktree/research/semantic-content-02/sc02/store.py", "KnowledgeIndex.find", "legacy_static",
     "SC02 source index → bounded result", "historical store API is not the active E3 query interface"),
    ("A", "worktree/research/semantic-learning-02/tools/b_compile.py", "run", "knowledge",
     "versioned AS-SRL + pinned read-only SC02 SQLite → same source-overlay SHA", "lineage witnessed for a native row and contract"),
    ("A", "worktree/research/semantic-learning-02/tools/b_compile.py", "decide", "knowledge",
     "aligned native slots + teacher rule → reviewed scoped mapping", "no exhaustive row-level audit of legacy release"),
    ("A", "../executable-memory-01/worktree/experiments/executable-memory-01/prototype/store.py", "Store.publish",
     "legacy_static", "local manifest → versioned active pointer", "historical EM01 API outside the frozen E3 path"),
    ("A", "../executable-memory-01/worktree/experiments/executable-memory-01/prototype/store.py", "Store.restore",
     "legacy_static", "pinned snapshot → active pointer restore", "historical EM01 API outside the frozen E3 path"),
    ("A", "../executable-memory-01/worktree/experiments/executable-memory-01/existing/unit_bridge.py", "install",
     "legacy_static", "reviewed class → existing memory registry", "EM01 Class activation lineage remains separate"),
    ("B", "../grammar-engine-02/worktree/experiments/grammar-engine-02/student/engine_ge.py", "parse_turn",
     "legacy_static", "GE02 grammar registry/turn → typed candidate", "historical GE02 parse route not used by E3"),
    ("C", "../grammar-engine-02/worktree/experiments/grammar-engine-02/student/engine_ge.py", "SessionGE.turn",
     "legacy_static", "GE02 session → world/answer", "historical alternate state path not run"),
    ("D", "../executable-learning-01/worktree/experiments/executable-learning-01/elu/runtime.py", "make_snapshot",
     "legacy_static", "ELU identifiers → executable learning snapshot", "EL01 installation/withdrawal has no v2 adapter"),
    ("D", "worktree/research/semantic-learning-02/sl02/local_training.py", "nll", "learning",
     "finite forest + local reference → loss and gradient", "not differentiable through full topology"),
    ("D", "worktree/research/semantic-learning-02/tools/train_local.py", "role_forests", "learning",
     "observation rows + aligned spans → reference assignment", "finite exact domain sample"),
    ("D", "worktree/research/semantic-learning-02/tools/train_local.py", "process", "prior_receipt",
     "exposed train/validation ledger → sparse optimizer/checkpoint", "original multi-epoch producer remains historic"),
    ("D", "worktree/research/semantic-learning-02/tools/select_checkpoint.py", "main", "prior_receipt",
     "validation/calibration → checkpoint ranking", "original E3 selection receipts, never reselected"),
    ("D", "worktree/research/semantic-conversion-01/benchmark/score.py", "full", "grading",
     "reference projection + isolated answer → strict outcome", "alternative equivalence is separately scored"),
    ("D", "worktree/research/semantic-learning-02/tools/grade_research.py", "metric_for_turn", "grading",
     "frozen reference and prediction → per-turn grade", "historical role reference granularity varies"),
    ("R0", "../../tools/research-console/console_cli.py", "gate", "console",
     "canonical task and pack → allowed/refused and WORKSTATE hash", "outside student runtime"),
    ("R0", "../../src/main/kotlin/logic/Main.kt", "main", "legacy_static",
     "existing CLI command dispatch", "formal entry excluded from FDA-02 mutation and dynamic tests"),
)


def parse_definitions(file):
    if file.suffix == ".kt":
        return {"main": {"line": next(i for i, line in enumerate(
            file.read_text(encoding="utf-8-sig").splitlines(), 1) if line.startswith("fun main")), "args": ["args"]}}
    root = ast.parse(file.read_text(encoding="utf-8-sig"))
    result = {}

    def visit(body, prefix=""):
        for item in body:
            if isinstance(item, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                label = prefix + item.name
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    result[label] = {"line": item.lineno, "args": [arg.arg for arg in (
                        *item.args.posonlyargs, *item.args.args, *item.args.kwonlyargs
                    ) if arg.arg not in ("self", "cls")]}
                visit(item.body, label + ".")
    visit(root.body)
    return result


def build_inventory(root, output, runs):
    status = Counter()
    evidence = {}
    for path in runs:
        report = json.loads(path.read_bytes())
        for symbol, count in report.get("per_symbol_case_support", {}).items():
            if count:
                evidence.setdefault(symbol, []).append({"cohort": path.name, "cases": count, "sha256": sha256_file(path)})
    data = []
    for module, methods in POINTS.items():
        base, name = module.split(".")
        owner = MODULES[base]
        if base == "sl02":
            path = root / "baseline/sl02-task" / base / (name + ".py")
        elif base == "adapters":
            path = root / "baseline/fda-base/fda-task" / base / (name + ".py")
        else:
            path = root / "baseline/fda-base/frozen/research" / owner / base / (name + ".py")
        definitions = parse_definitions(path)
        for qualname, defn in definitions.items():
            if qualname.split(".")[-1] not in methods:
                continue
            symbol = module + "." + qualname
            observed = evidence.get(symbol, [])
            dialogue = base == "solver02" and name == "memory" or (
                base == "sl01" and name == "contracts") or module.startswith("sl02.dialogue") or name == "commitment"
            stage = "C" if dialogue else "B"
            required = ("previous world, query or premise" if dialogue else "scope-local computation")
            data.append({"stage": stage, "module_owner": owner, "path": path.relative_to(root).as_posix(),
                         "symbol": symbol, "line": defn["line"], "source_sha256": sha256_file(path),
                         "inputs_or_contract": ", ".join(defn["args"]), "output_or_state": required,
                         "writes": "ephemeral session only" if dialogue else "in-memory candidates only",
                         "reachability": "reachable" if observed else "conditional",
                         "provenance": "observed_local" if observed else "hook_configured_not_witnessed",
                         "evidence": json.dumps(observed, separators=(",", ":")),
                         "gap": "terminal reachability depends on actual object edges and scope limits" if observed
                               else "no call evidenced in indexed target cohorts"})
    for stage, rel, symbol, how, contract, gap in WORKFLOWS:
        path = root / rel
        definition = parse_definitions(path).get(symbol) if path.is_file() else None
        version = sha256_file(path) if definition else ""
        files = {"knowledge": "KNOWLEDGE_CAUSAL.json", "learning": "LEARNABILITY_FUNNEL.json",
                 "grading": "REFERENCE_DIFFICULTY.json", "prior_receipt": "TRAINING_LEDGER of SL02",
                 "console": "BASELINE_RECEIPT.json"}
        receipt = files.get(how, "")
        if how in {"knowledge", "learning", "grading", "console"}:
            verified = (output / receipt).is_file()
        else:
            verified = False
        data.append({"stage": stage, "module_owner": rel.split("/")[-2], "path": rel, "symbol": symbol,
                     "line": definition["line"] if definition else "", "source_sha256": version,
                     "inputs_or_contract": contract, "output_or_state": "see contract",
                     "writes": "historical only" if how in {"legacy_static", "prior_receipt"} else "isolated research output",
                     "reachability": "reachable" if verified else "conditional" if definition else "not yet inspected",
                     "provenance": ("direct local witness" if verified else how if definition else "source_missing"),
                     "evidence": receipt if verified or how == "prior_receipt" else "", "gap": gap})
    for row in data:
        status[row["stage"], row["reachability"]] += 1
    with (output / "PATH_INVENTORY.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = DictWriter(stream, fieldnames=list(data[0]))
        writer.writeheader()
        writer.writerows(data)
    coverage = {
        "basis": "Selected operation boundaries and source workflows; counts are not system coverage percentages.",
        "status": "PARTIAL",
        "inventory_rows": len(data),
        "inventory_by_stage_and_reachability": {f"{stage}/{kind}": count for (stage, kind), count in status.items()},
        "witnesses": {
            "A": "KNOWLEDGE_CAUSAL.json; actual scoped native → SQLite row → executable source anchor and candidate",
            "B": "semantic replay and B2/B3/B4; original input, normalization, scopes, ranking, rejection and final output",
            "C": "DIALOGUE_FACTORIAL.json and cross-domain dry run; previous state, permission, supported result",
            "D": "LEARNABILITY_FUNNEL.json and B7; external reference, role candidate, update, new input regeneration",
        },
        "critical_open_paths": [
            "Legacy historical full corpus creation and version transactions have no replayable row-level lineage.",
            "SQLite rows feeding each surviving candidate are attested only where native witness IDs join captured recipients.",
            "Observer budgets and clipped values limit proof for individual candidate scopes. Python invocation edges are not data lineage.",
            "Formal production Kotlin, archived EM/GE/ELU, and real action routes were inventoried where inspected and not dynamically instrumented.",
            "Full training search topology and every original SL02 candidate-dependent update are not reconstructible as a differentiable graph.",
        ],
    }
    (output / "COVERAGE_MATRIX.json").write_text(json.dumps(coverage, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print(json.dumps(coverage, ensure_ascii=False))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, default=BUILD)
    parser.add_argument("--observation", type=Path, action="append", default=[])
    parser.add_argument("--output", type=Path, default=HOME_DIR / "evidence")
    args = parser.parse_args()
    build_inventory(args.build / "failure-diagnosis-02", args.output, args.observation)


if __name__ == "__main__":
    main()
