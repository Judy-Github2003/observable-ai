"""Codex, 2026-12-02. Prepare exact frozen Git blobs for the isolated SL01 CLI."""
from argparse import ArgumentParser
import json
from pathlib import Path
import shutil

from package_delivery import BASELINE, SCVC02_HEAD, SS01, SS01_HEAD, SS02, SS02_HEAD, TASK
from package_delivery import committed_files, git, sha, validate_runtime

NATIVE_PROJECTION_SHA256 = "bcba1f83c7f2ebe5b7735a2d59ac9c4279d93b4554cb7c22d7597512c472b7ea"
WEIGHT_PATH = "sl01/release_weights.json"


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--native-db", type=Path)
    parser.add_argument("--manifest", type=Path, help="Optional external SL01 runtime release manifest")
    args = parser.parse_args()
    head = git(args.repo,"rev-parse","--verify",args.commit+"^{commit}").decode().strip()
    git(args.repo,"merge-base","--is-ancestor",SS02_HEAD,head)
    sets = ((TASK,head,"sl01"), (SS02,SS02_HEAD,"solver02"), (SS01,SS01_HEAD,"solver01"),
            (BASELINE,SCVC02_HEAD,"scvc02"))
    all_files = {}
    for project, commit, package in sets:
        all_files.update(committed_files(args.repo,commit,project+"/"+package))
    ss02_manifest = json.loads(git(args.repo,"show",SS02_HEAD+":"+SS02+"/RELEASE_MANIFEST.json"))
    ss02_checked = validate_runtime(all_files,ss02_manifest,SS02,"solver02","weights.json")
    if len(ss02_checked) != 8:
        raise ValueError("a pinned SS02 runtime member is absent")
    parent_manifest = json.loads(git(args.repo,"show",SS01_HEAD+":"+SS01+"/evidence/RUNTIME_FREEZE.json"))
    for project in (SS01,BASELINE):
        keyset = {name.removeprefix("research/"):sha(blob) for name,blob in all_files.items()
                  if name.startswith(project+"/")}
        expected = {key:value for key,value in parent_manifest["runtime_blob_sha256"].items()
                    if key.startswith(project.removeprefix("research/")+"/")}
        if keyset != expected:
            raise ValueError(project+" prior runtime hash mismatch")
    manifest = json.loads(args.manifest.read_bytes()) if args.manifest else None
    if manifest is not None:
        validate_runtime(all_files,manifest,TASK,"sl01","release_weights.json")
    # The exact weight bytes are passed as an explicit guest CLI argument.
    weights = all_files[TASK+"/"+WEIGHT_PATH]
    runner = git(args.repo,"show",head+":"+TASK+"/evaluation/offline_probe.py")
    app = args.destination/"app"
    app.mkdir(parents=True,exist_ok=False)
    receipts = {}
    for project, _, _ in sets:
        for name, blob in all_files.items():
            if name.startswith(project+"/"):
                relative = name.removeprefix(project+"/")
                target = app/relative
                target.parent.mkdir(exist_ok=True,parents=True)
                target.write_bytes(blob)
                receipts[relative] = sha(blob)
    for name, blob in (("offline_transport.py",runner),("runtime-weights.json",weights)):
        (app/name).write_bytes(blob)
        receipts[name] = sha(blob)
    sources = {}
    if args.native_db:
        actual = sha(args.native_db.read_bytes())
        if actual != NATIVE_PROJECTION_SHA256:
            raise ValueError("approved 163-row source projection does not match its fixed hash")
        store = args.destination/"state"
        store.mkdir()
        native = store/"native-observations.sqlite"
        shutil.copy2(args.native_db,native)
        sources[native.name] = actual
    print(json.dumps({"candidate_commit":head, "parent_commit":SS02_HEAD, "runtime_sha256":receipts,
                      "assets_sha256":sources,"weights_sha256":sha(weights),"ss02_runtime_verified":8,
                      "candidate_manifest_verified":manifest is not None},sort_keys=True,indent=2))


if __name__=="__main__":
    main()
