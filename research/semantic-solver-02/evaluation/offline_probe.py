"""Codex, 2026-12-02. Runtime audit inside SS01's pinned, offline WSL jail."""
from argparse import ArgumentParser
from contextlib import redirect_stdout
import errno
import io
import json
import os
from pathlib import Path
import runpy
import socket
import sys

DIALOGUES = (
    ("小红把苹果放进盒子。", "盒子在教室。", "苹果在哪里？",
     "不对，盒子在办公室。", "苹果在哪里？"),
    ("小红没有把苹果放进盒子。", "盒子在教室。", "苹果在哪里？"),
    ("据说盒子在教室。", "盒子在哪里？"),
    ("盒子在教室。", "盒子没有在教室。", "盒子在哪里？"),
    ("教室发生了问题。",),
    ("学校鼓励学生买书。",),
)


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--parent-path", type=Path, required=True)
    cli.add_argument("--solver-path", type=Path, required=True)
    cli.add_argument("--source", type=Path)
    cli.add_argument("--stage", default="hybrid")
    cli.add_argument("--host-canary", type=Path)
    args = cli.parse_args()
    if (os.geteuid(), os.getegid()) != (65534, 65534):
        raise AssertionError("unexpected runtime security principal")
    with socket.socket() as sock:
        sock.settimeout(2)
        try:
            sock.connect(("192.0.2.1", 9))
        except OSError as error:
            if error.errno != errno.ENETUNREACH:
                raise
            blocked = errno.errorcode[error.errno]
        else:
            raise AssertionError("network sentinel accessible")
    if args.host_canary and args.host_canary.exists():
        raise AssertionError("host canary visible")

    events = []

    def audit(name, _):
        if name.startswith("socket."):
            events.append(name)
            raise RuntimeError("unexpected network in graded runtime")

    sys.addaudithook(audit)
    sys.path[0:0] = [str(args.solver_path), str(args.parent_path)]
    profiles = {"source_off": None}
    if args.source:
        profiles["source_on"] = args.source
    arms = {}
    for label, source in profiles.items():
        routes = arms[label] = {}
        for route in ("a", "b", "joint"):
            command = ["solver02", "--route", route, "--mode", args.stage, "--trace"]
            weights = args.solver_path / "runtime-weights.json"
            if weights.exists():
                command.extend(("--weights", str(weights)))
            if source:
                command.extend(("--source", str(source)))
            rows = []
            for dialogue in DIALOGUES:
                sys.argv = command + list(dialogue)
                with redirect_stdout(io.StringIO()) as captured:
                    runpy.run_module("solver02", run_name="__main__")
                parsed = [json.loads(line) for line in captured.getvalue().splitlines()]
                assert len(parsed) == len(dialogue)
                for turn, parsed_row in zip(dialogue, parsed):
                    state = parsed_row.get("state") or {}
                    memory = parsed_row["trace"].get("memory") or {}
                    assert memory and state["verified_world_write"] is False and state["external_action"] is False
                    hypotheses = memory["question"]["hypotheses"]
                    native = [row for row in parsed_row.get("interpretations", ())
                              if str(row["graph"].get("predicate", "")).startswith("source-")
                              and any(ref.startswith("OA:SC02:EVIDENCE:") for ref in row["evidence"])]
                    rows.append({
                        "utterance": turn, "parse_status": parsed_row["status"],
                        "proof": parsed_row.get("decision", {}).get("proof"),
                        "answer": parsed_row.get("answer"), "answer_status": state.get("answer_status"),
                        "memory_support": sum(bool(h["support"]) for h in hypotheses),
                        "native_predicates": sorted({row["graph"]["predicate"] for row in native}),
                        "verified_world_write": state["verified_world_write"],
                        "external_action": state["external_action"],
                    })
            routes[route] = rows
    assert not events
    print(json.dumps({
        "uid": os.geteuid(), "gid": os.getegid(), "network_sentinel": blocked,
        "host_canary_hidden": bool(args.host_canary), "runtime_socket_audit_events": events,
        "mode": args.stage, "weights_supplied": (args.solver_path / "runtime-weights.json").exists(),
        "turn_count": sum(len(rows) for routes in arms.values() for rows in routes.values()),
        "arms": arms,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
