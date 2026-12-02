"""Stage only runtime code, active lexeme projection and raw questions.

Codex, 2026-12-02. Reuse the parent research's hash-pinned Debian/chroot policy.
"""
from argparse import ArgumentParser
import ast
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
from shutil import copy2, copytree
import re
import sqlite3
import subprocess
import sys
import tarfile
from types import SimpleNamespace

from freeze import file_sha


MOD = Path(__file__).resolve().parents[1]
BANNED = {"socket", "urllib", "http", "requests", "httpx", "grpc", "subprocess", "ctypes",
          "openai", "ollama", "transformers", "torch", "sentence_transformers"}
SOURCE_QUERY = ("SELECT id, query, kind, source, body FROM knowledge "
                "WHERE kind='LEXICAL_SENSE_CLASS' AND source='HOWNET-OPEN' ORDER BY id")


def module_at(name, path):
    spec = spec_from_file_location(name, path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def digest_rows(rows):
    digest = sha256()
    number = 0
    for row in rows:
        digest.update(json.dumps(row, ensure_ascii=False, separators=(",", ":")).encode() + b"\n")
        number += 1
    return number, digest.hexdigest()


def projection(source, output):
    """Preserve the parent URI's entire reachable HowNet lexical view byte-for-byte."""
    if output.exists():
        raise FileExistsError(output)
    with sqlite3.connect(source.as_uri() + "?mode=ro", uri=True) as parent:
        with sqlite3.connect(output) as projected:
            projected.executescript("""
            CREATE TABLE knowledge(id TEXT PRIMARY KEY, query TEXT NOT NULL,
                kind TEXT NOT NULL, source TEXT NOT NULL, body TEXT NOT NULL) WITHOUT ROWID;
            CREATE INDEX knowledge_query ON knowledge(query, kind, source, id);
            """)
            projected.executemany("INSERT INTO knowledge VALUES (?,?,?,?,?)", parent.execute(SOURCE_QUERY))
            actual = digest_rows(projected.execute(SOURCE_QUERY))
        expected = digest_rows(parent.execute(SOURCE_QUERY))
    if actual != expected or actual[0] != 152544:
        raise ValueError("parent lexical projection differs")
    result = {"records": actual[0], "ordered_rows_sha256": actual[1],
              "database_sha256": file_sha(output), "source_query": SOURCE_QUERY}
    output.with_suffix(".manifest.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def imports(code):
    result = {}
    for file in sorted(code.rglob("*.py")):
        imports = set()
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8-sig"))):
            if isinstance(node, ast.Import):
                imports.update(alias.name.split(".")[0] for alias in node.names)
            if isinstance(node, ast.ImportFrom) and node.module and not node.level:
                imports.add(node.module.split(".")[0])
        if imports & BANNED:
            raise ValueError(f"runtime import policy: {file.name} {sorted(imports & BANNED)}")
        result[file.relative_to(code).as_posix()] = sorted(imports)
    return result


def stage(project, work, questions, parent, overlay, arm, budget, disabled, count=None,
          distro="ARLS-R03-Course-debian"):
    work.mkdir(parents=True, exist_ok=False)
    protocol = MOD.with_name("nlp-knowledge-01") / "tools"
    foundation = MOD.with_name("semantic-foundation-01") / "tools"
    sys.path.insert(0, str(foundation))
    legacy = module_at("isolation_build_contract", foundation / "evaluate.py")
    verified, packages = legacy.prepare_supervisor(
        work, SimpleNamespace(protocol_tools=protocol,
                              debs=project / "build/nlp-knowledge-01/private/debian",
                              sqlite_deb=project / "build/semantic-foundation-01/private" / legacy.SQLITE_DEB))
    prepared = work / "stage"
    app, native, inputs, state = (prepared / name for name in ("app", "native", "inputs", "state"))
    for folder in (app, native, inputs, state):
        folder.mkdir(parents=True)
    ignore = lambda directory, names: [name for name in names if name == "__pycache__" or name.endswith(".pyc")]
    audit = imports(MOD / "scv2")
    copytree(MOD / "scv2", app / "scv2", ignore=ignore)
    copy2(MOD / "benchmark/run.py", app / "run.py")
    copy2(MOD / "benchmark/isolated_guest.py", app / "isolated_student.py")
    copy2(protocol / "isolated_student.py", app / "nlpk_isolation.py")
    copy2(questions, inputs / "questions.json")
    (inputs / "intervention.json").write_text(json.dumps(
        {"arm": arm, "budget": budget, "disabled": disabled, "count": count}), encoding="utf-8")
    (inputs / "probe_paths.json").write_text("[]", encoding="utf-8")
    if parent is not None:
        manifest = json.loads(parent.with_suffix(".manifest.json").read_text(encoding="utf-8"))
        if manifest["database_sha256"] != file_sha(parent):
            raise ValueError("lexical projection changed")
        copy2(parent, state / "release.sqlite")
    if overlay is not None:
        copy2(overlay, state / "source_contracts.sqlite")
    bridge = module_at("network_isolated_bridge", verified / "linux_bridge.py")
    run_supervisor(bridge, verified / "isolate.sh", packages, prepared, work, distro)
    receipt = work / "output/isolation.json"
    result = json.loads(receipt.read_text(encoding="utf-8"))
    result["static_runtime_imports"] = audit
    result["staged_inputs_sha256"] = {path.relative_to(prepared).as_posix(): file_sha(path)
                                       for path in prepared.rglob("*") if path.is_file()}
    receipt.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def run_supervisor(bridge, isolator, packages, prepared, work, distro):
    # The 735 MB lexical database makes in-memory tar transfer unsuitable
    # when running several arms in parallel.
    bundle, returned, log = (work / name for name in ("stage.tar", "returned.tar", "supervisor.log"))
    with tarfile.open(bundle, "w") as archive:
        for path, target in ((isolator, "isolate.sh"), (packages, "debs"), (prepared, "prepared")):
            bridge.add_path(archive, path, target)
    command = ["wsl.exe", "-d", distro, "-u", "root", "--exec", "/bin/bash", "-c",
               bridge.SUPERVISOR, "scv2-isolated-transfer", "evaluate"]
    with bundle.open("rb") as source, returned.open("wb") as target, log.open("wb") as errors:
        completed = subprocess.run(command, stdin=source, stdout=target, stderr=errors, timeout=420)
    if completed.returncode:
        raise RuntimeError(f"isolated run timeout/error {completed.returncode}: {log}")
    context = re.search(rb"namespaces host=(net:\[\d+\]) guest=(net:\[\d+\])", log.read_bytes())
    if not context or context[1] == context[2]:
        raise ValueError("no isolated network namespace confirmed")
    export = work / "output"
    export.mkdir()
    with tarfile.open(returned, "r") as archive:
        archive.extractall(export, filter="data")
    receipt = export / "isolation.json"
    evidence = json.loads(receipt.read_bytes())
    evidence["namespace_separated"] = True
    receipt.write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")

def main():
    parser = ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    extract = sub.add_parser("project")
    extract.add_argument("--source", type=Path, required=True)
    extract.add_argument("--output", type=Path, required=True)
    run = sub.add_parser("run")
    for p in ("project", "work", "questions", "parent", "overlay"):
        run.add_argument("--" + p, type=Path, required=p in {"project", "work", "questions"})
    run.add_argument("--arm", choices=("a", "b", "joint"), required=True)
    run.add_argument("--budget", type=int, default=2048)
    run.add_argument("--count", type=int)
    run.add_argument("--disable", nargs="*", default=[])
    args = parser.parse_args()
    if args.action == "project":
        print(json.dumps(projection(args.source.resolve(), args.output.resolve()), ensure_ascii=False))
    else:
        stage(args.project.resolve(), args.work.resolve(), args.questions.resolve(), args.parent,
              args.overlay, args.arm, args.budget, args.disable, args.count)


if __name__ == "__main__":
    main()
