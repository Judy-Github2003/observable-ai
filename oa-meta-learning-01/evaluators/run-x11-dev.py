# Codex X11, 2026-12-04. Select bounded actual failures from the independent X10/X09 development receipts.
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import sys

BASE = Path(__file__).resolve().parents[1]
ROOT = BASE.parents[1]
TREE = BASE / "worktree/oa-fusion"
JAR = TREE / "runtime/build/libs/oa-fusion-runtime.jar"
JAVA = ROOT / "build/oa-fusion-01-prestart/toolchains/jdk28/jdk-28/bin/java.exe"
ASSESSOR = TREE / "evaluation/tools/x11-diagnostic-assess.py"
STOPS = {"UNKNOWN", "UNRESOLVED", "REJECTED", "RESOURCE_LIMIT", "ERROR"}
STAMP = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
DESTINATION = BASE / "dev/x11" / STAMP


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as reader:
        return list(csv.DictReader(reader, delimiter="\t"))


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def paths(directory, mapping):
    files = {key: directory / name for key, name in mapping.items()}
    if any(not p.is_file() for p in files.values()):
        return None
    return {key: p.relative_to(BASE).as_posix() for key, p in files.items()}


def collect_x10():
    study = BASE / "dev/x10"
    result_path = study / "X10_RESULT.json"
    if not result_path.is_file():
        return None
    result = json.loads(result_path.read_text(encoding="utf-8"))
    if result.get("phase") != "dev":
        raise ValueError("X11 may only consume X10 development runs")
    ordinary, = rows(study / "student/one-development-probe.tsv")
    # This independent lifecycle case reads 7 with the switch on. The fixture oracle assigns true.
    if ordinary["id"] != "lifecycle-1" or ordinary["domain"] != "LOGIC" or ordinary["args"] != "compose accessMetric(reading=i64:7,armed=bool:true) -> Bool3":
        raise ValueError("the preregistered X10 lifecycle input drifted")
    arm = study / "measure/A-plus-B"
    mapping = paths(arm, {"baseline":"active-v1.stdout.txt", "fault":"invalidated.stdout.txt", "comparison":"restored-C.stdout.txt",
                          "withdrawal":"revoke-A1.stdout.txt", "restore":"restore-A2.stdout.txt",
                          "old_pin":"old-C-still-invalid.stdout.txt", "recomposition":"persist-C-2.stdout.txt"})
    if mapping is None:
        return None
    return {"case_id":"x10-revoked-pinned-parent", "scope":"DEVELOPMENT_ONLY", "experiment":"X10_PARENT_WITHDRAWAL",
            "request_sha256":digest(ordinary["args"]), "expected_value":"true", "files":mapping}


def collect_x09():
    home = BASE / "dev/x09"
    latest = home / "LATEST.txt"
    if not latest.is_file():
        return None
    directory = (home / latest.read_text(encoding="utf-8").strip()).resolve()
    if not directory.is_relative_to(home):
        raise ValueError("X09 development snapshot escaped the candidate")
    sources = json.loads((directory / "X09_ACTUAL_FAILURES.json").read_text(encoding="utf-8"))
    for failure in sources:
        if failure["source"] != "actual_ordinary_development_request" or failure["student_status"] not in STOPS:
            continue
        original = str(failure["ordinary_trace"]).removesuffix(".trace.tsv")
        for action in failure["working_actions_in_equal_budget_ordinary_replay"]:
            if action == failure["bad_action"]:
                continue
            reference = "probe_counterfactual_" + action.lower()
            case_id = failure["run_id"]
            fault = [row for row in rows(directory / (original + ".student.tsv")) if row["id"] == case_id]
            control = [row for row in rows(directory / (reference + ".student.tsv")) if row["id"] == case_id]
            if len(fault) != 1 or fault != control:
                continue
            mapping = paths(directory, {"baseline":reference+".pred.tsv", "fault":original+".pred.tsv",
                                        "comparison":reference+".pred.tsv", "fault_trace":original+".trace.tsv",
                                        "comparison_trace":reference+".trace.tsv"})
            if mapping is None:
                continue
            return {"case_id":"x09-"+case_id, "scope":"DEVELOPMENT_ONLY", "experiment":"X09_ALTERNATIVE_ACTION",
                    "request_sha256":digest(fault[0]["args"]), "expected_value":failure["expected"], "files":mapping,
                    "rows":{k:case_id for k in ("baseline", "fault", "comparison")}}
    return None


def assessor(*args):
    previous = sys.argv
    sys.argv = [str(ASSESSOR), "--workspace", str(BASE), *map(str,args)]
    try:
        runpy.run_path(str(ASSESSOR), run_name="__main__")
    finally:
        sys.argv = previous


if not JAR.is_file() or not JAVA.is_file():
    raise RuntimeError("expected the isolated candidate runtime JAR and locked Java")
cases = [case for case in (collect_x10(), collect_x09()) if case is not None]
if not cases:
    raise RuntimeError("there is no independent actual development-failure contrast yet")
DESTINATION.mkdir(parents=True, exist_ok=False)
manifest = DESTINATION / "CONTROLLED_MANIFEST.json"
write_json(manifest, {"scope":"DEVELOPMENT_ONLY", "cases":cases})
freeze = DESTINATION / "freeze"
assessor("prepare",manifest,freeze)
outputs = []
for arm in ("TRUE", "MASKED", "SHAM"):
    result = DESTINATION / f"{arm}.output.tsv"
    trace = DESTINATION / f"{arm}.trace.tsv"
    run = subprocess.run([str(JAVA), "-Xms16m", "-Xmx256m", "-Dfile.encoding=UTF-8", "-jar", str(JAR),
                          "meta-diagnose", str(freeze/"student"/f"{arm}.tsv"),str(result),str(trace)],
                         cwd=TREE, stdin=subprocess.DEVNULL, capture_output=True, text=True,encoding="utf-8",timeout=30)
    if run.returncode:
        raise RuntimeError(f"X11 {arm}: exit {run.returncode}; {run.stderr[-500:]}")
    outputs.append(result)
assessor("score",freeze,DESTINATION/"DIAGNOSTIC_ASSESSMENT.json",*outputs)
write_json(DESTINATION/"RECEIPT.json", {"path":DESTINATION.relative_to(BASE).as_posix(),
    "accepted_development_cases":[case["case_id"] for case in cases],"arms":3,
    "learning_gain":"NOT_TESTED","unobserved_P3_fields":["training effects","revision effectiveness","independent heldout improvement","misrepair"],
    "output":"DIAGNOSTIC_ASSESSMENT.json"})
print("OA_X11_DEVELOPMENT_RECEIPT="+str(DESTINATION.relative_to(BASE)),flush=True)
