"""Codex, 2026-12-02. Resolve FDA-02 inputs and open isolated frozen engines."""
from contextlib import contextmanager
from pathlib import Path
import json
import sys

HOME_DIR = Path(__file__).resolve().parents[1]
BUILD = Path("C:/自研逻辑模型/build")


def locations(build=BUILD, baseline=None):
    prev = build / "semantic-learning-02"
    frozen = prev / "private/release-E3"
    bundle = baseline or build / "failure-diagnosis-02/baseline"
    return {
        "previous": prev,
        "freeze": frozen,
        "app": bundle / "sl02-task",
        "fda": bundle / "fda-base",
        "source": build / "semantic-content-02/private/release.sqlite",
        "overlay": build / "semantic-conversion-02/private/evaluation/final-offline-paired/stage/state/source_contracts.sqlite",
        "context_overlay": build / "semantic-conversion-02/private/micls-context-r02.json",
        "source_overlay": frozen / "data/source_overlay.json",
        "weights": frozen / "data/release_weights.json",
    }


@contextmanager
def study_arm(paths, arm, *, native=True, corpus=True):
    if arm not in {"stock", "E0", "E3"}:
        raise ValueError("unknown study arm")
    app = str(paths["app"])
    if app not in sys.path:
        sys.path.insert(0, app)
    from sl02.runtime import open_engine, verify_environment, checksum
    options = {n: paths[n] for n in ("source", "overlay", "context_overlay")} if corpus else {}
    frozen, pins, sl01 = verify_environment(paths["fda"], **options)
    if native and corpus:
        options["source_overlay"] = paths["source_overlay"]
        pins["native"] = checksum(options["source_overlay"])
    if arm == "E3":
        options.update(json.loads(paths["weights"].read_bytes()))
        options.pop("version", None)
        options.pop("contract_version", None)
        options = {key: val for key, val in options.items()
                   if key in ("event_weights", "role_weights", "root_weights", "source",
                              "overlay", "context_overlay", "source_overlay")}
        pins["E3"] = checksum(paths["weights"])
    with open_engine(frozen, arm="" if arm == "stock" else "ABCD", **options) as engine:
        yield engine, pins, sl01
