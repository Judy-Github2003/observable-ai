"""Audit offline conversion entry points in a one-shot interpreter. Codex, 2026-12-01."""

from collections import Counter
import json
from pathlib import Path
import runpy
import sys


HERE = Path(__file__).resolve().parent
ENTRIES = {"convert.py", "mapping_probe.py"}


def main():
    if len(sys.argv) < 3 or sys.argv[2] not in ENTRIES:
        raise SystemExit("usage: python audit_offline.py RECEIPT convert.py|mapping_probe.py [arguments]")
    receipt, entry, *args = sys.argv[1:]
    blocked = Counter()

    def network_or_process(event, _args):
        if event.startswith("socket.") or event in {
            "subprocess.Popen", "os.system", "os.posix_spawn", "os.spawn",
            "_winapi.CreateProcess",
        }:
            blocked[event] += 1
            raise RuntimeError(f"offline audit blocked {event}")

    sys.addaudithook(network_or_process)
    sys.argv = [entry, *args]
    outcome = "ERROR"
    try:
        runpy.run_path(str(HERE / entry), run_name="__main__")
        outcome = "PASS"
    finally:
        Path(receipt).write_text(json.dumps({
            "entry": entry, "status": outcome, "blocked_events": dict(blocked),
            "python_version": sys.version.split()[0],
        }, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
