"""Codex, 2026-12-02. Kernel-isolated transport check of the actual solver CLI."""
import argparse
import errno
import io
import json
import os
from pathlib import Path
import runpy
import socket
import sys
from contextlib import redirect_stdout


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--parent-path", type=Path, required=True)
    cli.add_argument("--solver-path", type=Path, required=True)
    cli.add_argument("--source", type=Path)
    cli.add_argument("--overlay", type=Path)
    cli.add_argument("--stage")
    cli.add_argument("--host-canary")
    options = cli.parse_args()
    if os.geteuid() == 0:
        raise SystemExit("Run under an unprivileged UID inside an isolated Linux network namespace.")
    with socket.socket() as probe:
        probe.settimeout(2)
        try:
            probe.connect(("192.0.2.1", 9))
        except OSError as err:
            if err.errno != errno.ENETUNREACH:
                raise
            blocked = errno.errorcode[err.errno]
        else:
            raise AssertionError("offline sentinel was unexpectedly reachable")

    host_canary_hidden = not Path(options.host_canary).exists() if options.host_canary else None
    if options.host_canary and not host_canary_hidden:
        raise AssertionError("unexpected host filesystem visibility")
    net_devices = Path("/proc/net/dev")
    interfaces = None
    if net_devices.exists():
        interfaces = tuple(line.split(":")[0].strip() for line in
                           net_devices.read_text().splitlines()[2:] if ":" in line)
        assert interfaces == ("lo",), interfaces

    events = []
    def audit(event, args):
        if event.startswith("socket."):
            events.append(event)
            raise RuntimeError("unexpected runtime socket attempt: " + event)

    sys.addaudithook(audit)
    sys.path[0:0] = [str(options.solver_path), str(options.parent_path)]
    context_probe = "学校鼓励学生买书。"
    dialogues = ((
        "小王买了书。",
        "小王把苹果交给了小李。",
        "如果老师买了苹果，那么学生没有看见苹果。",
        "老师说：“学生看见了书”。",
        "小王买了书，随后交给了小李。",
        context_probe,
    ), ("教室发生了问题。",), (context_probe,))
    cases = tuple(turn for row in dialogues for turn in row)
    arms = {}
    recipes = {"source_off": (None, None)}
    if options.source:
        recipes["source_on"] = (options.source, options.overlay)
    for arm, (source, overlay) in recipes.items():
        routes = arms[arm] = {}
        for route in ("a", "b", "joint"):
            cmd = ["solver01", "--route", route, "--trace"]
            for flag, value in (("--source", source), ("--overlay", overlay),
                                ("--stage", options.stage)):
                if value is not None:
                    cmd.extend((flag, str(value)))
            parsed = []
            # Retain one dialogue for state/proof serialization and isolate the
            # two nominal source probes from unrelated discourse context.
            for dialogue in dialogues:
                sys.argv = cmd + list(dialogue)
                with redirect_stdout(io.StringIO()) as capture:
                    runpy.run_module("solver01", run_name="__main__")
                parsed.extend(json.loads(line) for line in capture.getvalue().splitlines())
            if len(parsed) != len(cases):
                raise AssertionError(f"CLI produced {len(parsed)} records for {len(cases)} turns")
            result = routes[route] = []
            for turn in parsed:
                native_graphs = [
                    candidate["graph"] for candidate in turn["candidates"]
                    if candidate["complete"] and candidate["graph"].get("predicate", "").startswith("source-")
                    and any(ref.startswith("OA:SS01:MAP:AS-SRL:") for ref in candidate["evidence"])
                    and any(ref.startswith("OA:SC02:EVIDENCE:") for ref in candidate["evidence"])
                ]
                result.append(dict(
                    status=turn["status"],
                    predicate=(turn.get("graph") or {}).get("predicate"),
                    operator=(turn.get("graph") or {}).get("operator"),
                    solver_stage=turn["trace"].get("solver_mode"),
                    solver_reason=turn["trace"].get("solver_reason"),
                    native_candidate_count=len(native_graphs),
                    native_predicates=sorted({graph["predicate"] for graph in native_graphs}),
                    scoped_controller=any(
                        graph.get("roles", {}).get("action", {}).get("roles", {}).get("agent", {}).get("name")
                        == "学生" and graph.get("roles", {}).get("recipient", {}).get("name") == "学生"
                        for graph in native_graphs
                    ),
                    verified_world_write=turn.get("state", {}).get("verified_world_write"),
                    external_action=turn.get("state", {}).get("external_action"),
                ))
    if options.source:
        for route, on in arms["source_on"].items():
            off = arms["source_off"][route]
            assert on[-2]["native_candidate_count"] > 0
            assert on[-1]["native_candidate_count"] > 0 and on[-1]["scoped_controller"]
            assert on[-3]["native_candidate_count"] > 0 and on[-3]["scoped_controller"]
            assert off[-2]["native_candidate_count"] == off[-1]["native_candidate_count"] == 0
    if events:
        raise AssertionError(events)
    print(json.dumps({"uid": os.geteuid(), "gid": os.getegid(), "interfaces": interfaces,
                      "network_sentinel": blocked, "runtime_audit_socket_events": events,
                      "host_canary_hidden": host_canary_hidden,
                      "stage": options.stage or "CLI default", "turn_count": len(cases) * 3 * len(arms),
                      "dialogue_lengths": [len(row) for row in dialogues],
                      "cases": cases, "arms": arms}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
