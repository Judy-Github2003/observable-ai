"""NLP-KNOWLEDGE-01 sandbox worker. Codex, 2026-12-01."""

from collections import Counter
import errno
import hashlib
import json
import os
from pathlib import Path
import socket
import sys
from time import perf_counter_ns


APP = Path("/app")
NATIVE = Path("/native")
INPUTS = Path("/inputs")
STATE = Path("/state")
OUT = Path("/out")
READ_ROOTS = (APP, NATIVE, INPUTS, STATE, OUT, Path("/usr/lib/python3.11"))
WRITE_ROOTS = (STATE, OUT)


def read(path):
    return json.loads(path.read_bytes())


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n",
                    encoding="utf-8")


def prove_isolation(probes):
    """Probe the operating-system boundary before installing the Python audit policy."""
    if os.getuid() != 65534 or os.getgid() != 65534:
        raise RuntimeError("unprivileged runtime user is required")
    if Path("/mnt").exists() or Path("/proc").exists():
        raise RuntimeError("unexpected host mount in the isolated root")
    statuses = []
    for name in probes:
        try:
            fd = os.open(name, os.O_RDONLY)
        except FileNotFoundError:
            statuses.append({"path_sha256": hashlib.sha256(name.encode()).hexdigest(),
                             "status": "ENOENT"})
        else:
            os.close(fd)
            raise RuntimeError("host source is visible in the isolated process")
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as direct:
        try:
            direct.connect(("192.0.2.1", 9))
        except OSError as error:
            if error.errno != errno.ENETUNREACH:
                raise
            network = "ENETUNREACH"
        else:
            raise RuntimeError("isolated process has a route to the network")
    return {"uid": os.getuid(), "gid": os.getgid(), "source_probes": statuses,
            "network_route_probe": network, "host_mounts_present": False}


def enforce(events):
    def audit(event, args):
        if event.startswith("socket.") or event in {
            "subprocess.Popen", "os.system", "os.spawn", "os.posix_spawn", "ctypes.dlopen",
        }:
            events["blocked_runtime_network_process_or_native_loading"] += 1
            raise PermissionError(f"isolated runtime denies {event}")
        if event != "open":
            return
        raw, mode, flags = args
        if isinstance(raw, int):
            return
        path = Path(os.fsdecode(raw)).resolve()
        write_mask = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
        roots = WRITE_ROOTS if flags is not None and flags & write_mask else READ_ROOTS
        root = next((parent for parent in roots if path.is_relative_to(parent)), None)
        if root is None:
            events["blocked_runtime_file_access"] += 1
            raise PermissionError("isolated runtime denied unlisted file path")
        events[f"open_events:{root}"] += 1

    sys.addaudithook(audit)


def answers(engine, requests, native_activity=None):
    results, durations = [], []
    for request in requests:
        if set(request) != {"case_id", "query"}:
            raise ValueError("evaluation request must contain only case_id and query")
        start = perf_counter_ns()
        results.append(engine.answer(request))
        durations.append(perf_counter_ns() - start)
        if native_activity is not None:
            native_activity.append({
                "case_id": request["case_id"],
                "trace_events": len(engine.last_trace),
            })
    return results, durations


def main():
    phase = sys.argv[1]
    if phase == "evaluate":
        if {path.name for path in INPUTS.iterdir()} != {"questions.json", "intervention.json", "probe_paths.json"}:
            raise RuntimeError("unapproved material in evaluation inputs")
        paths = read(INPUTS / "probe_paths.json")
        if len(paths) < 3:
            raise RuntimeError("missing source/graph disconnection probes")
    else:
        paths = ["/mnt/c", "/proc/version", "/dev/tcp"]
    isolation = prove_isolation([*paths, sys.argv[2]])
    metrics = Counter()
    enforce(metrics)
    if phase == "probe":
        write(OUT / "isolation.json", {"phase": phase, "operating_system": isolation,
                                      "python_version": sys.version.split()[0], "audit": dict(metrics)})
        return

    sys.path.insert(0, str(APP))
    from student.state import StudentStore
    from student.query import QueryEngine
    store = StudentStore(STATE, NATIVE)

    if phase == "teach":
        items = read(INPUTS / "train.json")
        lessons = read(INPUTS / "lessons.json")
        release = store.teach(items, lessons)
        write(OUT / "teach.json", {"release_id": release.identity, "teaching_inputs": len(items),
                                  "teaching_units": len(lessons), "active": len(release.active),
                                  "observations": len(release.observations), "native_release_id": release.native.identity})
    elif phase == "evaluate":
        requests = read(INPUTS / "questions.json")
        intervention = read(INPUTS / "intervention.json")
        active = store.load()
        native_activity = []
        main_answers, times = answers(QueryEngine.from_release(active), requests, native_activity)
        write(OUT / "D.json", main_answers)
        write(OUT / "D_latency.json", times)
        write(OUT / "D_native_activity.json", native_activity)
        # Specific retraction and whole-state removal test distinct causal dependencies.
        probes = intervention["requests"]
        before, _ = answers(QueryEngine.from_release(active), probes)
        partial = store.revoke_knowledge(intervention["knowledge_id"])
        after, _ = answers(QueryEngine.from_release(partial), probes)
        restored = store.restore(active.identity)
        restored_probes, _ = answers(QueryEngine.from_release(restored), probes)
        empty = store.ablate_all()
        ablated, _ = answers(QueryEngine.from_release(empty), requests)
        write(OUT / "D_ablated.json", ablated)
        last = store.restore(active.identity)
        replay, _ = answers(QueryEngine.from_release(last), requests)
        write(OUT / "D_restored.json", replay)
        write(OUT / "revision_answers.json", {"BASELINE": before, "REVOKED": after,
                                              "RESTORED": restored_probes})
        write(OUT / "intervention.json", {
            "original_release": active.identity, "partial_release": partial.identity,
            "whole_ablation_release": empty.identity, "restored_release": last.identity,
            "before": before, "after_revoke": after, "after_restore": restored_probes,
            "replay_equal": main_answers == replay, "active": len(active.active),
            "after_revoke_active": len(partial.active), "ablated_active": len(empty.active),
            "full_replay_requests": len(requests),
            "native_method_trace_events": sum(item["trace_events"] for item in native_activity),
        })
    else:
        raise ValueError(f"unsupported isolated phase {phase}")

    write(OUT / "isolation.json", {"phase": phase, "operating_system": isolation,
                                  "python_version": sys.version.split()[0], "audit": dict(metrics),
                                  "external_models_called": 0})
    if any(key.startswith("blocked_runtime_") for key in metrics):
        raise RuntimeError("student attempted an access outside its isolated runtime scope")


if __name__ == "__main__":
    main()
