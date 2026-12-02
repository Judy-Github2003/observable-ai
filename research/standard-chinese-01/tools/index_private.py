"""Codex, 2026-12-03. Inventory private evidence and recheck frozen custody without publishing paths."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from stcn.io import local_assets, read, save, sha


def run(build,root,evidence):
    fr=build/"fda-repair-01"
    recorded=read(fr/"operations/FR01_PRIVATE_INDEX.json")
    verified=0
    for row in recorded["files"]:
        file=fr/"private"/row["relative"]
        if file.stat().st_size!=row["bytes"] or sha(file)!=row["sha256"]:
            raise RuntimeError("A frozen FR01 private asset changed")
        verified+=1
    loc=local_assets(build)
    manifest=read(loc["manifest"])
    for name,target in manifest["runtime_and_replay_tools_sha256"].items():
        if sha(loc["app"]/name)!=target:
            raise RuntimeError("A frozen E3 runtime file changed")
    assets=manifest["assets_sha256"]|{"weights":manifest["weights_sha256"],
              "source_overlay":manifest["private_source_overlay_sha256"]}
    for key,target in assets.items():
        path=loc["fda"]/"frozen/checkpoint.json" if key=="w1" else loc[key]
        if sha(path)!=target:
            raise RuntimeError("A frozen E3 source changed")
    started=read(root/"operations/BASELINE_RECEIPT.json")
    formal={"formal_entry_sha256":sha(build.parent/"src/main/kotlin/logic/Main.kt"),
            "formal_build_sha256":sha(build.parent/"build.gradle.kts")}
    if any(formal[x]!=started[x] for x in formal):
        raise RuntimeError("Formal project route changed")
    private=root/"private"
    index=[]
    for file in sorted(private.rglob("*")):
        if not file.is_file() or file.is_symlink():
            continue
        rel=file.relative_to(private)
        if any(part in {"app","code","__pycache__","unpacked","copied_source"} for part in rel.parts):
            continue
        stat=file.stat()
        h=sha(file)
        after=file.stat()
        if (stat.st_size,stat.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):
            raise RuntimeError("Evidence is still being written")
        index.append({"relative":rel.as_posix(),"sha256":h,"bytes":stat.st_size})
    index_path=root/"operations/STCN_PRIVATE_INDEX.json"
    save(index_path,{"status":"VERIFIED","records":index})
    out={"status":"PASS","private_index_sha256":sha(index_path),"private_files":len(index),
         "private_bytes":sum(row["bytes"] for row in index),"distribution_only_branch":True,
         "frozen_FR01_files_verified":verified,"frozen_FR01_index_sha256":sha(fr/"operations/FR01_PRIVATE_INDEX.json"),
         "frozen_E3_files_verified":len(manifest["runtime_and_replay_tools_sha256"]),
         "rechecked_asset_hashes":assets,"formal":formal,
         "counts":dict(Counter(r["relative"].split("/")[0].split("-")[0] for r in index)),
         "scope":"child evidence indexes omit reproducible staged application/code snapshots; aggregate only"}
    save(evidence,out)
    print(len(index),verified,len(manifest["runtime_and_replay_tools_sha256"]))


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    for name in ("build","root","out"):
        p.add_argument("--"+name,type=Path,required=True)
    a=p.parse_args()
    run(a.build,a.root,a.out)
