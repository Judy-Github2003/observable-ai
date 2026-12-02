"""Codex, 2026-12-03. Separate live source sense counts, distinct forms and splits."""
from argparse import ArgumentParser
from pathlib import Path
import json
import sqlite3

from lex_assets import OVERLAY, PARENT, save


def query(path, statement):
    db = sqlite3.connect(path.resolve(strict=True).as_uri()+"?mode=ro&immutable=1",uri=True)
    try:
        db.execute("PRAGMA query_only=1")
        if db.execute("PRAGMA query_only").fetchone()[0] != 1:
            raise ValueError("source must remain query-only")
        return {value for value, in db.execute(statement)}
    finally:
        db.close()


def compare(build):
    cow = query(build/OVERLAY, "SELECT DISTINCT form FROM lexical")
    hownet = query(build/PARENT, "SELECT DISTINCT query FROM knowledge WHERE "
                               "kind='LEXICAL_SENSE_CLASS' AND source='HOWNET-OPEN'")
    return {"COW_distinct_index_forms":len(cow),"HowNet_distinct_index_forms":len(hownet),
            "orthographic_intersection":len(cow&hownet),"union_distinct_forms":len(cow|hownet),
            "read_scope":"immutable indexed inventory only; no active use or global uniqueness claim"}


if __name__ == "__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("--build",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    data=compare(a.build)
    save(a.out,data)
    print(json.dumps(data,ensure_ascii=False))
