"""Reconstruct the frozen SC01 exam and score SC01 and SC02 on the exact same items.

Codex, 2026-12-02. Only text and stable case IDs enter the isolated guest.
"""
from argparse import ArgumentParser
import ast
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
from shutil import copy2, copytree
import subprocess
import sys
import tarfile
from types import SimpleNamespace

from sc02.runtime import inherited_paths
from sc02.store import BUILD, MODULE, file_sha, read, write

SC01 = MODULE.with_name("semantic-content-01")
SF01 = MODULE.with_name("semantic-foundation-01")
PROTOCOL = MODULE.with_name("nlp-knowledge-01") / "tools"


def module_at(name, file, roots=()):
    for path in roots:
        sys.path.insert(0, str(path))
    spec = spec_from_file_location(name, file)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def examine(root, db, working, distro, trial_lattice):
    sc = root / "build/semantic-content-01/private"
    foundation = root / "build/semantic-foundation-01/private"
    nko = root / "build/nlp-knowledge-01/private"
    old = module_at("prior_exam", SC01 / "tools/evaluate.py", (SC01 / "tools",))
    sf = module_at("sf_examination", SF01 / "tools/evaluate.py", (SF01 / "tools",))
    exam_file = sc / "corpus-r2/authentic_exam.json"
    dialogue = sc / "teaching-r2/authored_dialogue_probe.json"
    expected = read(SC01 / "evidence/AUTHENTIC_CORPUS.json")["authentic_exam_sha256"]
    dialogue_pin = read(SC01 / "evidence/TEACHING_PRODUCTION.json")["output_files_sha256"][dialogue.name]
    if file_sha(exam_file) != expected or file_sha(dialogue) != dialogue_pin:
        raise ValueError("frozen exam drift")
    documents = old.treebank_inputs(foundation / "treebank/sentences.jsonl", SC01)
    documents.extend({"id": f"TA-{i:02}", "bucket": row.get("stratum", "authentic_annotated"),
                      "turns": [row["text"]], "gold": row["gold"]}
                     for i, row in enumerate(read(exam_file), 1))
    documents.extend({"id": f"DLG-{i:02}", "bucket": "synthetic_dialogue",
                      "turns": [turn["text"] for turn in row["turns"]],
                      "gold": [turn["semantic_ir"] for turn in row["turns"]]}
                     for i, row in enumerate(read(dialogue), 1))
    working.mkdir(parents=True, exist_ok=False)
    protocol, debs = sf.prepare_supervisor(working, SimpleNamespace(
        protocol_tools=PROTOCOL, debs=nko / "debian",
        sqlite_deb=foundation / sf.SQLITE_DEB))
    stage = working / "stage"
    app, inputs, state, native = (stage / folder for folder in ("app", "inputs", "state", "native"))
    for folder in (app, inputs, state, native):
        folder.mkdir(parents=True)
    ignore = lambda _folder, paths: [name for name in paths if name == "__pycache__" or name.endswith(".pyc")]
    for source in (SC01 / "sco", SC01 / "content", MODULE / "sc02"):
        copytree(source, app / source.name, ignore=ignore)
    (app / "sfo").mkdir()
    for name in ("runtime.py", "inject.py", "runtime_lexicon.py", "runtime_rules.py", "runtime_semantics.py"):
        copy2(SF01 / "sfo" / name, app / "sfo" / name)
    for extractor in ("sources_annotation.py", "sources_grammar.py", "sources_lexical.py",
                       "sources_extra_sentence.py", "sources_crosswoz_sentence.py"):
        if (MODULE / extractor).is_file():
            copy2(MODULE / extractor, app / extractor)
    copy2(MODULE / "tools/exam_guest.py", app / "isolated_student.py")
    copy2(SC01 / "tools/isolated_student.py", app / "prior_entry.py")
    copy2(PROTOCOL / "isolated_student.py", app / "nlpk_isolation.py")
    chart, memory, prior_db = inherited_paths(root)
    copy2(chart / "chart.py", native / "chart.py")
    copy2(memory / "memory.py", native / "memory.py")
    (state / "lexical").mkdir()
    for filename in ("lexicon.sqlite", "manifest.json"):
        copy2(prior_db / filename, state / "lexical" / filename)
    copy2(db, state / "sc02.sqlite")
    write(inputs / "questions.json", [{"id": d["id"], "turns": d["turns"]} for d in documents])
    write(inputs / "intervention.json", {"directed_ili": list(sf.forward_only_probes(nko).values()),
                                           "trial_lattice": trial_lattice})
    write(inputs / "probe_paths.json", ["/mnt/c", "/proc/version", "/source/COW-1.1.jsonl",
         "/source/HOWNET-OPEN.jsonl", "/source/DocFEE.jsonl", "/source/Kyoto.conllu"])
    audit = sf.check_runtime_imports(stage)
    denied = {"socket", "urllib", "http", "requests", "httpx", "openai", "ollama",
              "transformers", "torch", "subprocess"}
    for module in ("runtime.py", "store.py", "semantics.py", "requests.py",
                   "source_lattice.py", "lattice_study.py"):
        file = app / "sc02" / module
        imports = set()
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8-sig"))):
            if isinstance(node, ast.Import):
                imports.update(name.name.split(".")[0] for name in node.names)
            elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
                imports.add(node.module.split(".")[0])
        if imports & denied:
            raise ValueError(f"unexpected external dependency {module}: {sorted(imports & denied)}")
        audit["checked_files"][f"app/sc02/{module}"] = sorted(imports)
    audit["trial_lattice_code_sha256"] = {
        name: file_sha(app / "sc02" / name) for name in ("lattice_study.py", "source_lattice.py")
    }
    # The exam distro deliberately has no Windows mounts. Transfer the staged
    # inputs over binary pipes, while keeping a disk-backed tar at this scale.
    bridge = module_at("sc02_supervisor_bridge", protocol / "linux_bridge.py")
    package_tar, response_tar = working / "staged-inputs.tar", working / "sandbox-output.tar"
    with tarfile.open(package_tar, "w") as archive:
        bridge.add_path(archive, protocol / "isolate.sh", "isolate.sh")
        bridge.add_path(archive, debs, "debs")
        bridge.add_path(archive, stage, "prepared")
    command = ["wsl.exe", "-d", distro, "-u", "root", "--exec", "/bin/bash", "-c",
               bridge.SUPERVISOR, "sc02-isolated-transfer", "evaluate"]
    log = working / "supervisor.log"
    with package_tar.open("rb") as source, response_tar.open("wb") as target, log.open("wb") as errors:
        completed = subprocess.run(command, stdin=source, stdout=target, stderr=errors, timeout=700)
    if completed.returncode:
        raise ValueError(f"isolated exam exited with {completed.returncode}; see supervisor.log")
    results = working / "output"
    bridge.export_contents(response_tar.read_bytes(), results)
    isolation = read(results / "isolation.json")
    import re
    match = re.search(rb"namespaces host=(net:\[\d+\]) guest=(net:\[\d+\])", log.read_bytes())
    if not match or match[1] == match[2]:
        raise ValueError("student received no independent network namespace")
    isolation["namespace_separated"] = True
    summaries = old.summarize(documents, read(results / "answers.json"), sf)
    output = {"frozen_exam_sha256": expected, "dialogue_gold_sha256": dialogue_pin,
              "summary": {arm: value["by_bucket"] for arm, value in summaries.items()},
              "isolation": isolation, "static_dependency_audit": audit,
              "release": read(results / "release.json")}
    print(json.dumps({"summary": output["summary"], "isolation": isolation}, ensure_ascii=False))
    return output


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True, type=Path)
    p.add_argument("--db", required=True, type=Path)
    p.add_argument("--run", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--distro", default="ARLS-R03-Course-debian")
    p.add_argument("--trial-lattice", action="store_true")
    args = p.parse_args()
    write(args.out, examine(args.root.resolve(), args.db, args.run, args.distro, args.trial_lattice))
