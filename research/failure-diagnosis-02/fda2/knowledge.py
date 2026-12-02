"""Codex, 2026-12-02. Join exact compiler and runtime knowledge receipts."""
from contextlib import closing
from hashlib import file_digest
from inspect import getsourcefile
from pathlib import Path
import json
import sqlite3


def file_sha(path):
    with Path(path).open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def code_ref(symbol):
    path = Path(getsourcefile(symbol))
    return {"symbol": f"{symbol.__module__}:{symbol.__qualname__}", "sha256": file_sha(path)}


def read_normalized(release, record_id):
    """Resolve the compiler's exact primary key without mutable SQLite access."""
    query = "SELECT body FROM knowledge WHERE id=? AND source=? AND kind=?"
    args = (record_id, "AS-SRL", "PREDICATE_OCCURRENCE")
    with closing(sqlite3.connect(Path(release).resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        assert db.execute("PRAGMA query_only").fetchone() == (1,)
        plan = tuple(line[-1] for line in db.execute("EXPLAIN QUERY PLAN " + query, args))
        row = db.execute(query, args).fetchone()
    return (json.loads(row[0]) if row else None), {"condition": query, "params": args, "plan": plan,
                                                    "read_only": True, "hits": int(row is not None)}


def partition_witnesses(compiled, target):
    row = compiled["contracts"][target]
    return {**compiled, "contracts": {**compiled["contracts"], target: {**row, "witnesses": []}}}


def deactivate(engine, predicate, form, replacement=None):
    """Use only the fresh probe engine. Keep anchor indexing and all other frames."""
    key = (predicate, form)
    active = engine.sl02_source_contracts.pop(key)
    if replacement is not None:
        engine.sl02_source_contracts[key] = replacement
    return active
