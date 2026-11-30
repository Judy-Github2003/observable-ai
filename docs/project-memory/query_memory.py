"""Codex, 2026-11-30. Read a project memory checkout without a network dependency."""
import argparse
import csv
import gzip
import json
from pathlib import Path


def csv_rows(root, name):
    unpacked=root/name
    packed=root/(name+".gz")
    if packed.is_file():
        with gzip.open(packed,"rt",encoding="utf-8",newline="") as stream:
            yield from csv.DictReader(stream)
    else:
        with unpacked.open(encoding="utf-8",newline="") as stream:
            yield from csv.DictReader(stream)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("key",help="A work ID, task ID, physical artifact ID, or archive package ID")
    parser.add_argument("--directory",type=Path,default=Path(__file__).resolve().parent)
    parser.add_argument("--limit",type=int,default=40)
    args=parser.parse_args()
    key=args.key.casefold()
    tables={
        "WORK_LEDGER.csv":("work_id","task_id","parent_task_id","commit_sha"),
        "ARTIFACT_INDEX.csv":("artifact_id","sha256"),
        "ARCHIVE_INDEX.csv":("archive_id","package_id","artifact_id","task_id","sha256"),
        "ARCHIVE_MEMBER_INDEX.csv":("member_id","package_id","nested_package_id"),
    }
    if key.startswith("a-"):
        tables={"WORK_ARTIFACT_LINKS.csv":("artifact_id",),**tables}
    found=0
    for table,columns in tables.items():
        for row in csv_rows(args.directory,table):
            if any(str(row.get(column,"")).casefold()==key for column in columns):
                print(json.dumps({"table":table,**row},ensure_ascii=False))
                found+=1
                if found>=args.limit:
                    return
    if not found:
        raise SystemExit(1)


if __name__=="__main__":
    main()
