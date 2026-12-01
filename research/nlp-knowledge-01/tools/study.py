"""Prepare least-privilege inputs and evaluate the three access controls. Codex, 2026-12-01."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import shutil
import sys
from time import perf_counter_ns


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def read(path):
    return json.loads(path.read_bytes())


def write(path, value):
    path.write_bytes((json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n").encode())


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def training(cohort):
    return [entry["item"] for entry in cohort["items"] if entry["split"] == "TRAIN"]


def stage_code(stage, native_root):
    from student.native import text_hash
    app = stage / "app"
    native = stage / "native"
    app.mkdir()
    native.mkdir()
    (app / "student").mkdir()
    shutil.copyfile(ROOT / "tools/isolated_student.py", app / "isolated_student.py")
    for path in sorted((ROOT / "student").iterdir()):
        if path.suffix == ".py" or path.name == "native_lock.json":
            shutil.copyfile(path, app / "student" / path.name)
    for name, sha in read(ROOT / "student/native_lock.json")["files"].items():
        path = native_root / name
        if text_hash(path) != sha:
            raise ValueError(f"native source digest mismatch: {name}")
        (native / name).write_bytes(path.read_text(encoding="utf-8").encode())


def question_only(path):
    questions = read(path)
    if any(set(q) != {"case_id", "query"} for q in questions):
        raise ValueError("question-only handoff violated")
    return questions


def prepare(args):
    args.stage.mkdir()
    stage_code(args.stage, args.native_root)
    inputs = args.stage / "inputs"
    inputs.mkdir()
    if args.phase == "teach":
        from jsonschema import Draft202012Validator

        cohort = read(args.private / "cohort.json")
        lessons = read(args.private / "lessons.json")
        schema = Draft202012Validator(read(ROOT / "schemas/knowledge_item.schema.json"))
        for entry in cohort["items"]:
            schema.validate(entry["item"])
        schema = Draft202012Validator(read(ROOT / "schemas/research_elu.schema.json"))
        for lesson in lessons:
            schema.validate(lesson)
        rows = training(cohort)
        expected = {row["knowledge_id"] for row in rows}
        offered = [identity for lesson in lessons for identity in lesson["knowledge_item_ids"]]
        if len(offered) != len(expected) or set(offered) != expected:
            raise ValueError("lessons differ from the frozen TRAIN scope")
        write(inputs / "train.json", rows)
        static = args.private / "static_train.json"
        if static.exists() and read(static) != rows:
            raise ValueError("static graph changed since its initial freeze")
        if not static.exists():
            write(static, rows)
        write(inputs / "lessons.json", lessons)
    else:
        exam = args.private / "exam-frozen"
        write(inputs / "questions.json", question_only(exam / "questions.json"))
        plan = read(exam / "intervention.json")
        if "revoke_item_id" not in plan:
            raise ValueError("revocation experiment unavailable")
        write(inputs / "intervention.json", {
            "knowledge_id": plan["revoke_item_id"],
            "requests": question_only(exam / "revocation_questions.json"),
        })
        # References are tested from the guest only. No source bytes are staged.
        scoped = [args.normalized / "COW-1.1.jsonl", args.normalized / "HOWNET-OPEN.jsonl",
                  args.private / "cohort.json"]
        windows_mount_paths = []
        for path in scoped:
            path = path.resolve()
            if not path.is_file() or not path.drive:
                raise ValueError("isolation probe must refer to a present Windows file")
            windows_mount_paths.append(f"/mnt/{path.drive[0].lower()}/" + "/".join(path.parts[1:]))
        write(inputs / "probe_paths.json", windows_mount_paths)
        state = args.private / "teaching/state"
        for path in state.rglob("*"):
            if path.is_symlink():
                raise ValueError("learned snapshot contains a symlink")
        shutil.copytree(state, args.stage / "state")
    print(f"{args.phase}: prepared {len(list(inputs.iterdir()))} files")


def block_external(metrics):
    def audit(event, _args):
        if event.startswith("socket.") or event in {"subprocess.Popen", "os.system", "os.spawn", "os.posix_spawn"}:
            metrics[event] += 1
            raise PermissionError(f"control runtime denies {event}")
    sys.addaudithook(audit)


def controls(args):
    from student.query import QueryEngine

    external = Counter()
    block_external(external)
    asks = question_only(args.private / "exam-frozen/questions.json")
    args.out.mkdir()
    init = perf_counter_ns()
    record_access = 0
    if args.arm == "A":
        view = []
    elif args.arm == "C":
        view = read(args.private / "static_train.json")
    else:
        import cohort

        resources, locked, lock = cohort.source_locks(args.normalized, args.resource_manifest)
        membership = read(args.private / "membership.json")
        if membership["plan"]["lock"] != lock:
            raise ValueError("current pinned sources differ from frozen membership")
        membership["record_membership"] = [
            item for item in membership["record_membership"] if item["split"] == "TRAIN"
        ]
        rows = cohort.pick_rows(args.normalized, locked, membership["record_membership"], require_line_hash=True)
        live = cohort.project(membership, rows, resources)
        record_access = len(rows)
        view = training(live)
        if view != read(args.private / "static_train.json"):
            raise ValueError("pinned live-source projection differs from the static TRAIN scope")
    engine = QueryEngine(view)
    preparation_ns = perf_counter_ns() - init
    traces = []
    durations = []
    for question in asks:
        start = perf_counter_ns()
        traces.append(engine.answer(question))
        durations.append(perf_counter_ns() - start)
    write(args.out / f"{args.arm}.json", traces)
    write(args.out / "receipt.json", {
        "arm": args.arm, "requests": len(asks), "knowledge_rows": len(view),
        "source_records_read_at_evaluation": record_access,
        "setup_ns": preparation_ns, "request_latencies_ns": durations,
        "external_model_calls": 0, "audit": dict(external)
    })
    if external:
        raise ValueError("control attempted disallowed external access")
    print(f"{args.arm}: {len(asks)} requests, {record_access} pinned source rows read")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    stage = sub.add_parser("prepare")
    stage.add_argument("--phase", choices=("teach", "evaluate"), required=True)
    stage.add_argument("--private", type=Path, required=True)
    stage.add_argument("--normalized", type=Path, required=True)
    stage.add_argument("--stage", type=Path, required=True)
    stage.add_argument("--native-root", type=Path, required=True)
    ctl = sub.add_parser("control")
    ctl.add_argument("--arm", choices=("A", "B", "C"), required=True)
    ctl.add_argument("--private", type=Path, required=True)
    ctl.add_argument("--normalized", type=Path, required=True)
    ctl.add_argument("--resource-manifest", type=Path, required=True)
    ctl.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    {"prepare": prepare, "control": controls}[args.action](args)


if __name__ == "__main__":
    main()
