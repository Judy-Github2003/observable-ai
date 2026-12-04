# Codex X11, 2026-12-04. Run the bounded PG support follow-up using the independent evaluator distribution.
from collections import Counter
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
from time import monotonic

BASE = Path(__file__).resolve().parents[1]
ROOT = BASE.parents[1]
TREE = BASE / "worktree/oa-fusion"
JAVA = ROOT / "build/oa-fusion-01-prestart/toolchains/jdk28/jdk-28/bin/java.exe"
JAR = TREE / "runtime/build/libs/oa-fusion-runtime.jar"
LIB = TREE / "evaluation/build/install/evaluation/lib"
PILOT = ROOT / "build/oa-ablation-01/registered/student/normal.tsv"
EVALUATOR = "oa.fusion.evaluation.MetaProgramPanel"
OUTPUT = BASE / "sealed/pg" / datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run(name, *command):
    start = monotonic()
    with (OUTPUT / (name + ".stdout.txt")).open("wb") as stdout, (OUTPUT / (name + ".stderr.txt")).open("wb") as stderr:
        process = subprocess.run([str(arg) for arg in command], cwd=OUTPUT, stdin=subprocess.DEVNULL,
                                 stdout=stdout, stderr=stderr, timeout=60)
    if process.returncode:
        error = (OUTPUT / (name + ".stderr.txt")).read_text(encoding="utf-8", errors="replace").strip()
        raise RuntimeError(f"{name}: {process.returncode}: {error[-800:]}")
    return round((monotonic()-start)*1000, 3)


if not JAVA.is_file() or not JAR.is_file() or not LIB.is_dir() or not PILOT.is_file():
    raise RuntimeError("expected locked Java, candidate runtime JAR, evaluator installDist and exact PR 26 inputs")
OUTPUT.mkdir(parents=True, exist_ok=False)
common = (JAVA,"-Xms16m","-Xmx256m","-Dfile.encoding=UTF-8")
judge = (*common,"-cp",str(LIB / "*"),EVALUATOR)
initial = {"candidate_runtime_sha256":sha(JAR), "pilot_student_sha256":sha(PILOT)}
freeze = OUTPUT / "freeze"
a = run("prepare",*judge,"prepare",PILOT,freeze)
student = freeze / "student/PGR.tsv"
gold = freeze / "judge/PGR.gold.tsv"
initial.update(student_input_sha256=sha(student), evaluator_gold_sha256=sha(gold))
prediction = OUTPUT / "PREDICTIONS.tsv"
b = run("runtime",*common,"-jar",JAR,"batch","--input",student,"--output",prediction,"--trace",OUTPUT/"TRACE.tsv")
scored = OUTPUT / "SCORES.tsv"
c = run("score",*judge,"score",freeze,prediction,scored)
if initial != {"candidate_runtime_sha256":sha(JAR), "pilot_student_sha256":sha(PILOT),
               "student_input_sha256":sha(student), "evaluator_gold_sha256":sha(gold)}:
    raise RuntimeError("sealed input, output baseline or student candidate drift")
with scored.open(encoding="utf-8-sig",newline="") as stream:
    rows = list(csv.DictReader(stream, delimiter="\t"))
counts=Counter((row["group"],row["pass"]) for row in rows)
receipt={**initial,"rc":0,"cases":len(rows),"resource_ms":{"prepare":a,"runtime":b,"score":c},
         "scores":{group:{"correct":counts[group,"true"],"incorrect":counts[group,"false"]}
                   for group in sorted({row["group"] for row in rows})},
         "correctness_is_support_contract_only":True,"report":OUTPUT.relative_to(BASE).as_posix()}
(OUTPUT/"RECEIPT.json").write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
print("OA_META_PG_FOLLOWUP="+json.dumps(receipt,ensure_ascii=False),flush=True)
