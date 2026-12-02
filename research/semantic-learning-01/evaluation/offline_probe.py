"""Codex, 2026-12-02. Student CLI verification inside the pinned rootless WSL jail."""
from argparse import ArgumentParser
from contextlib import redirect_stdout
import errno
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import runpy
import socket
import sys

DIALOGUES = (
    ("小红把苹果放进盒子。","盒子在教室。","苹果在哪里？",
     "不对，盒子在办公室。","苹果在哪里？"),
    ("小红没有把苹果放进盒子。","盒子在教室。","苹果在哪里？"),
    ("据说盒子在教室。","盒子在哪里？"),
    ("盒子在教室。","盒子没有在教室。","盒子在哪里？"),
    ("教室发生了问题。",),
    ("学校鼓励学生买书。",),
)


def check_network(host_canary):
    if (os.geteuid(),os.getegid()) != (65534,65534):
        raise AssertionError("unexpected runtime security principal")
    with socket.socket() as remote:
        remote.settimeout(2)
        try:
            remote.connect(("192.0.2.1",9))
        except OSError as error:
            if error.errno != errno.ENETUNREACH:
                raise
            blocked = errno.errorcode[error.errno]
        else:
            raise AssertionError("network sentinel accessible")
    if host_canary and host_canary.exists():
        raise AssertionError("host canary visible")
    return blocked


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--parent-path",type=Path,required=True)
    parser.add_argument("--solver-path",type=Path,required=True)
    parser.add_argument("--source",type=Path)
    parser.add_argument("--stage",default="knowledge")
    parser.add_argument("--host-canary",type=Path)
    args = parser.parse_args()
    if args.stage!="knowledge":
        raise ValueError("frozen audit expects the SL01 knowledge arm")
    blocked = check_network(args.host_canary)
    events = []

    def audit(name,_):
        if name.startswith("socket."):
            events.append(name)
            raise RuntimeError("unexpected network in SL01 runtime")

    sys.addaudithook(audit)
    sys.path[0:0] = [str(args.solver_path),str(args.parent_path)]
    weights = args.solver_path/"runtime-weights.json"
    weights_hash = sha256(weights.read_bytes()).hexdigest()
    profiles = {"source_off":None}
    if args.source:
        profiles["source_on"]=args.source
    arms = {}
    for label,source in profiles.items():
        routes = arms[label] = {}
        for route in ("a","b","joint"):
            command = ["sl01","--checkpoint",str(weights),"--knowledge","--route",route]
            if source:
                command.extend(("--source",str(source)))
            rows = []
            for dialogue in DIALOGUES:
                sys.argv = command + list(dialogue)
                with redirect_stdout(io.StringIO()) as captured:
                    runpy.run_module("sl01",run_name="__main__")
                results = [json.loads(line) for line in captured.getvalue().splitlines()]
                if len(results)!=len(dialogue):
                    raise AssertionError("CLI result count does not match input turns")
                for text,result in zip(dialogue,results):
                    state = result["state"]
                    if state["verified_world_write"] is not False or state["external_action"] is not False:
                        raise AssertionError("offline student changed an authorized world or performed an action")
                    supported = [candidate["graph"]["predicate"] for candidate in result.get("interpretations",())
                        if str(candidate["graph"].get("predicate","")).startswith("source-")
                        and any(ref.startswith("OA:SC02:EVIDENCE:") for ref in candidate.get("evidence",()))]
                    rows.append({"utterance":text,"status":result["status"],"answer":result.get("answer"),
                                 "answer_status":state.get("answer_status"),
                                 "native_predicates":sorted(set(supported)),
                                 "verified_world_write":state["verified_world_write"],
                                 "external_action":state["external_action"]})
            routes[route]=rows
    if events:
        raise AssertionError("observed socket events in student engine")
    print(json.dumps({"uid":os.geteuid(),"gid":os.getegid(),"network_sentinel":blocked,
                      "host_canary_hidden":bool(args.host_canary),"runtime_socket_audit_events":events,
                      "release_weight_sha256":weights_hash,"knowledge":True,
                      "turn_count":sum(len(rows) for routes in arms.values() for rows in routes.values()),
                      "arms":arms},ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
