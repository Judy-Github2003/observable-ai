"""Codex, 2026-12-02: OS-offline paired scoring input stage; no references mounted."""
from argparse import ArgumentParser
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
from shutil import copy2, copytree
from types import SimpleNamespace
import sys

from run_candidate import LEGACY, digest


def module_at(name, path):
    spec = spec_from_file_location(name, path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def stage(options):
    options.work.mkdir(exist_ok=False, parents=True)
    old = options.legacy_module
    foundation = old.with_name("semantic-foundation-01") / "tools"
    policy = old.with_name("nlp-knowledge-01") / "tools"
    sys.path.insert(0, str(old / "benchmark"))
    sys.path.insert(0, str(foundation))
    legacy_policy = module_at("legacy_package_policy", foundation / "evaluate.py")
    protocol, packages = legacy_policy.prepare_supervisor(options.work, SimpleNamespace(
        protocol_tools=policy, debs=options.project / "build/nlp-knowledge-01/private/debian",
        sqlite_deb=options.project / "build/semantic-foundation-01/private" / legacy_policy.SQLITE_DEB,
    ))
    supervised = module_at("legacy_offline_supervisor", old / "benchmark/offline.py")
    prepared = options.work / "stage"
    app, native, inputs, state = [prepared / name for name in ("app", "native", "inputs", "state")]
    for folder in (app, native, inputs, state):
        folder.mkdir(parents=True)
    ignore = lambda directory, names: [n for n in names if n == "__pycache__" or n.endswith(".pyc")]
    candidate = options.candidate_module / "scvc02"
    audit = {"baseline": supervised.imports(old / "scv2"), "candidate": supervised.imports(candidate)}
    copytree(candidate, app / "scvc02", ignore=ignore)
    base = app / "legacy"
    base.mkdir()
    copytree(old / "scv2", base / "scv2", ignore=ignore)
    (base / "benchmark").mkdir()
    copy2(old / "benchmark/run.py", base / "benchmark/run.py")
    module = Path(__file__).resolve().parent
    copy2(module / "run_candidate.py", app / "run_candidate.py")
    copy2(module / "isolated_candidate_guest.py", app / "isolated_student.py")
    copy2(policy / "isolated_student.py", app / "nlpk_isolation.py")
    copy2(options.input, inputs / "questions.json")
    manifest = options.parent.with_suffix(".manifest.json")
    expected = json.loads(manifest.read_bytes())
    if expected["database_sha256"] != digest(options.parent):
        raise ValueError("parent lexical projection drift")
    copy2(options.parent, state / "release.sqlite")
    copy2(options.overlay, state / "source_contracts.sqlite")
    if options.context_overlay:
        copy2(options.context_overlay, state / "compiled_context.json")
    spec = {"budget": options.budget, "route": options.route, "beam": options.beam,
            "display": options.display, "diagnostic": options.diagnostic, "count": options.count,
            "engine": options.engine, "source_overlay_sha256": digest(options.overlay),
            "context_overlay_sha256": digest(options.context_overlay) if options.context_overlay else None,
            "dataset_sha256": digest(options.input)}
    (inputs / "intervention.json").write_text(json.dumps(spec), encoding="utf-8")
    (inputs / "probe_paths.json").write_text("[]", encoding="utf-8")
    start_pins = {path.relative_to(prepared).as_posix(): digest(path)
                  for path in sorted(prepared.rglob("*")) if path.is_file()}
    bridge = module_at("scvc02_isolated_bridge", protocol / "linux_bridge.py")
    supervised.run_supervisor(bridge, protocol / "isolate.sh", packages, prepared, options.work, options.distro)
    receipt = options.work / "output/isolation.json"
    result = json.loads(receipt.read_text(encoding="utf-8"))
    result["static_runtime_imports"] = audit
    result["staged_file_sha256"] = start_pins
    receipt.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({key: result[key] for key in ("operating_system", "audit", "named_model_calls",
                                                   "staged_gold", "raw_source_files", "results")},
                     ensure_ascii=False))


def main():
    parser = ArgumentParser(description=__doc__)
    for key in ("project", "work", "input", "parent", "overlay", "candidate_module"):
        parser.add_argument("--" + key.replace("_", "-"), required=True, type=Path)
    parser.add_argument("--legacy-module", default=LEGACY, type=Path)
    parser.add_argument("--context-overlay", type=Path)
    parser.add_argument("--engine", choices=("baseline", "candidate", "both"), default="both")
    parser.add_argument("--route", choices=("a", "b", "joint"), default="b")
    parser.add_argument("--budget", type=int, default=2048)
    parser.add_argument("--beam", type=int, default=16)
    parser.add_argument("--display", type=int, default=12)
    parser.add_argument("--diagnostic", action="store_true")
    parser.add_argument("--count", type=int)
    parser.add_argument("--distro", default="ARLS-R03-Course-debian")
    stage(parser.parse_args())


if __name__ == "__main__":
    main()
