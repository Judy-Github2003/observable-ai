# Codex X11, 2026-12-04. Independent oracle and arm projection for observed ordinary-path failures.
import argparse
import csv
import hashlib
import json
from pathlib import Path
import re

BASE = None
ALLOWED_CASE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\Z")
HEADER = ("case_id", "arm", "evidence_sha256", "status", "stage", "correct_path", "complete", "local_reference", "candidates")
ARMS = ("TRUE", "MASKED", "SHAM")
STOPS = {"UNKNOWN", "UNRESOLVED", "REJECTED", "RESOURCE_LIMIT", "ERROR"}


def scoped_path(name):
    path = Path(name)
    fixed = (BASE / path if not path.is_absolute() else path).resolve(strict=True)
    if not fixed.is_relative_to(BASE) or not fixed.is_file() or fixed.stat().st_size > 2_000_000:
        raise ValueError(f"expected a bounded independent development receipt: {name}")
    return fixed


def record(path, row_id=None):
    raw = path.read_bytes()
    text = raw.decode("utf-8-sig")
    if text.lstrip().startswith("{"):
        data = json.loads(text)
        if all(key in data for key in ("status", "value", "reason")):
            return str(data["status"]), str(data["value"]), str(data["reason"])
        for key in ("stdout", "out", "command_output"):
            if isinstance(data.get(key), str):
                text = data[key]
                break
    lines = [line for line in text.splitlines() if line]
    if lines and lines[0].startswith("id\t"):
        hits = [r for r in csv.DictReader(lines, delimiter="\t") if row_id is None or r.get("id") == row_id]
        if len(hits) != 1:
            raise ValueError(f"ambiguous prediction TSV row in {path.name}")
        hit = hits[0]
        return hit["status"], hit["value"], hit["reason"]
    hits = [r.split("\t") for r in lines if r.split("\t", 1)[0] in STOPS | {"OK"}]
    if len(hits) != 1 or len(hits[0]) < 3:
        raise ValueError(f"expected one actual normalized run receipt in {path.name}")
    return tuple(hits[0][:3])


def evidence_action(path, row_id):
    rows = [r for r in csv.DictReader(path.read_text(encoding="utf-8-sig").splitlines(), delimiter="\t")
            if r.get("run_id") == row_id and r.get("mechanism") == "DMRV-SELECT"]
    found = []
    for row in rows:
        if row.get("event") != "PRODUCED":
            continue
        attributes = dict(cell.split("=", 1) for cell in row.get("reason", "").split("|") if "=" in cell)
        if all(key in attributes for key in ("action", "public_task_sha256", "search_budget", "legal_actions")):
            found.append(attributes)
    if len(found) != 1 or not re.fullmatch(r"[a-f0-9]{64}", found[0]["public_task_sha256"]):
        raise ValueError("strategy arm requires exactly one observed DMRV selection and public-task digest")
    return found[0]


def provenance(files):
    return {key: {"path": path.relative_to(BASE).as_posix(), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
            for key, path in files.items()}


def evaluate_pair(row):
    case_id = row["case_id"]
    if not ALLOWED_CASE.fullmatch(case_id):
        raise ValueError("invalid case ID")
    if row.get("scope") != "DEVELOPMENT_ONLY" or not re.fullmatch("[a-f0-9]{64}", row.get("request_sha256", "")):
        raise ValueError("the same ordinary request digest must be supplied for the bounded development comparison")
    names = row["files"]
    files = {k: scoped_path(p) for k, p in names.items()}
    indexes = row.get("rows", {})
    before, fault, after = (record(files[key], indexes.get(key)) for key in ("baseline", "fault", "comparison"))
    expected = str(row["expected_value"])
    if before[:2] != ("OK", expected) or after[:2] != ("OK", expected):
        raise ValueError("independent controls failed their dev-oracle equality check")
    if fault[0] not in STOPS or fault[1]:
        raise ValueError("ordinary failure intake requires a no-result disposition; successful wrong values use a future protocol")
    experiment = row["experiment"]
    independent = {"case_id":case_id,"scope":row["scope"],"experiment":experiment,"request_sha256":row["request_sha256"],
        "gold_value":expected,"raw_baseline":before,"raw_failure":fault,"raw_comparison":after,"evidence_files":provenance(files)}
    if experiment == "X10_PARENT_WITHDRAWAL":
        transition = files["withdrawal"].read_text(encoding="utf-8-sig").splitlines()
        recovery = files["restore"].read_text(encoding="utf-8-sig").splitlines()
        withdrawn = [line.split("\t") for line in transition if line.startswith("REVOKED\t")]
        restored = [line.split("\t") for line in recovery if line.startswith("ACTIVE\t")]
        if len(withdrawn) != 1 or len(restored) != 1 or len(withdrawn[0]) < 4 or len(restored[0]) < 4:
            raise ValueError("no single exact-parent withdrawal and restoration receipt")
        if withdrawn[0][1] != restored[0][1] or int(withdrawn[0][2]) >= int(restored[0][2]):
            raise ValueError("restoration does not extend the withdrawn parent identity")
        recovery_detail = {}
        if "old_pin" in files or "recomposition" in files:
            old_pin = record(files["old_pin"])
            recomposed = [line.split("\t") for line in files["recomposition"].read_text(encoding="utf-8-sig").splitlines()
                          if line.startswith("ACTIVE\t")]
            if old_pin[0] not in STOPS or old_pin[1] or len(recomposed) != 1 or len(recomposed[0]) < 4:
                raise ValueError("expected the old parent pin to remain invalid until explicit recomposition")
            recovery_detail = {"old_pin_after_parent_restoration":old_pin, "recomposed":recomposed[0][1:4]}
        independent.update(cause="WITHDRAWAL_OF_NAMED_PARENT_VERSION", evidence_level="CONTROLLED_DEVELOPMENT_CONTRAST",
                           withdrawn_parent=withdrawn[0][1:4], restored_parent=restored[0][1:4], expected_stage="RETRIEVAL",
                           **recovery_detail)
        stage, count = "RETRIEVAL", "0"
    elif experiment == "X09_ALTERNATIVE_ACTION":
        failed_action = evidence_action(files["fault_trace"], indexes.get("fault") or case_id)
        reference_action = evidence_action(files["comparison_trace"], indexes.get("comparison") or case_id)
        if failed_action["action"] == reference_action["action"] or any(
            failed_action[key] != reference_action[key] for key in ("public_task_sha256", "search_budget", "legal_actions")
        ):
            raise ValueError("the strategy contrast must vary only the selected action within a matched task and budget")
        independent.update(cause="SELECTED_ACTION_HAS_NO_APPROVED_COMMIT", evidence_level="ACTION_LEVEL_DEVELOPMENT_CONTRAST",
                           observed_failed_action=failed_action["action"], observed_reference_action=reference_action["action"],
                           verified_public_task_sha256=failed_action["public_task_sha256"], expected_stage="SEARCH")
        stage, count = "SEARCH", "UNKNOWN"
    else:
        raise ValueError("unregistered controlled development experiment")
    # The student gets a digest and coarse observations only. Causal interpretation, gold and exact parent identities stay here.
    digest = independent["evidence_files"]["fault"]["sha256"]
    narrowed = (case_id, digest, fault[0], stage, "NO", "YES", "YES", count)
    return narrowed, independent


def new_tsv(path, header, rows):
    with path.open("x", newline="", encoding="utf-8") as output:
        w = csv.writer(output, delimiter="\t", lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)


def new_json(path, value):
    with path.open("x", encoding="utf-8") as output:
        output.write(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def prepare(manifest, destination):
    registry = json.loads(scoped_path(manifest).read_text(encoding="utf-8"))
    pairs = registry.get("cases", [])
    if not 1 <= len(pairs) <= 12 or len({r["case_id"] for r in pairs}) != len(pairs):
        raise ValueError("expected 1–12 unique development cases")
    conditions = {arm: [] for arm in ARMS}
    claims = []
    for row in pairs:
        (case_id, digest, status, stage, path, complete, reference, count), claim = evaluate_pair(row)
        for arm in ARMS:
            visible = (stage, path, complete, reference, count) if arm == "TRUE" else (
                "UNKNOWN", "UNKNOWN", "YES" if arm == "SHAM" else "UNKNOWN", "UNKNOWN", "UNKNOWN")
            conditions[arm].append((case_id, arm, digest, status, *visible))
        claims.append(claim)
    root = Path(destination).resolve()
    if not root.is_relative_to(BASE):
        raise ValueError("study output must stay in the independent candidate workspace")
    root.mkdir(parents=True, exist_ok=False)
    (root / "student").mkdir()
    (root / "judge").mkdir()
    for arm in ARMS:
        new_tsv(root / "student" / f"{arm}.tsv", HEADER, conditions[arm])
    new_json(root / "judge" / "controlled_causes.json", claims)
    print(json.dumps({"cases":len(claims),"arms":ARMS,"scope":"DEVELOPMENT_ONLY","state_updates_authorized":False}, ensure_ascii=False))


def score(freeze, outputs, destination):
    causes = json.loads(scoped_path(str(Path(freeze) / "judge" / "controlled_causes.json")).read_text(encoding="utf-8"))
    conditions = {}
    for arm, output in zip(ARMS, outputs, strict=True):
        raw = scoped_path(output).read_text(encoding="utf-8-sig").splitlines()
        rows = list(csv.DictReader(raw, delimiter="\t"))
        key = {r.get("case_id"): r for r in rows}
        if len(key) != len(rows) or len(key) != len(causes):
            raise ValueError("missing or duplicated diagnostic case arms")
        conditions[arm] = key
    scored = []
    for claim in causes:
        for arm in ARMS:
            row = conditions[arm][claim["case_id"]]
            expected_digest = claim["evidence_files"]["fault"]["sha256"]
            if (row["arm"], row["status"], row["evidence_sha256"]) != (arm, "PLAN_ONLY", expected_digest):
                raise ValueError("diagnosis output does not match the pre-registered evidence/arm")
            if (row["logical_cost"], row["search_budget"], row["training_samples"], row["revisions"], row["learning_state_changes"]) != ("1", "1", "0", "0", "0"):
                raise ValueError("diagnosis crossed the locked planning budget or reported a state mutation")
            if arm != "TRUE" and row["effective_stage"] != "UNKNOWN":
                raise ValueError("masked or sham arm leaked a fault stage")
            scored.append({"case_id":claim["case_id"],"arm":arm,"cause":claim["cause"],"evidence_level":claim["evidence_level"],
                           "stage_alignment":row["effective_stage"]==claim["expected_stage"],"route":row["route"],"planned_action":row["plan"],
                           "diagnostic_cost":1,"learning_samples":0,"revision_count":0,"state_changes":0,"elapsed_ns":int(row["elapsed_ns"])})
    target = Path(destination).resolve()
    if not target.is_relative_to(BASE):
        raise ValueError("diagnostic score output escaped candidate workspace")
    new_json(target, {"assessed":"intake provenance, arm isolation and bounded planning", "learning_gain":"NOT_TESTED",
                      "causal_diagnostic_repair":"NOT_TESTED", "rows":scored})
    print(json.dumps({"rows":len(scored),"learning_gain":"NOT_TESTED"}, ensure_ascii=False))


parser = argparse.ArgumentParser()
parser.add_argument("--workspace", type=Path, help="scope for all study files (defaults to the containing authorized workspace)")
modes = parser.add_subparsers(required=True, dest="mode")
p = modes.add_parser("prepare")
p.add_argument("manifest")
p.add_argument("destination")
p = modes.add_parser("score")
p.add_argument("freeze")
p.add_argument("destination")
p.add_argument("outputs", nargs=3)
args = parser.parse_args()
base = args.workspace or next((p for p in Path(__file__).resolve().parents if (p / "PREFLIGHT.json").is_file()), None)
if base is None or not base.is_dir():
    parser.error("--workspace must identify the independently scoped development workspace")
BASE = base.resolve()
if args.mode == "prepare":
    prepare(args.manifest, args.destination)
else:
    score(args.freeze, args.outputs, args.destination)
