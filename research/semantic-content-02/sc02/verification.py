"""Measure actual active release dispatch, completeness and reversible ablations.

Codex, 2026-12-02. Only aggregate counts and digests are exported.
"""
from argparse import ArgumentParser
import ctypes
import json
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from .runtime import Student, inherited_paths, publish_prior, research_release
from .store import digest, write


def distribution(times):
    samples = sorted(times)
    return {"probes": len(samples), "p50_ms": round(median(samples) / 1e6, 6),
            "p95_ms": round(samples[(len(samples) - 1) * 95 // 100] / 1e6, 6)}


def memory_bytes():
    if hasattr(ctypes, "windll"):
        # PROCESS_MEMORY_COUNTERS_EX exposes physical working set including SQLite pages.
        from ctypes import wintypes
        class Memory(ctypes.Structure):
            _fields_ = [("size", wintypes.DWORD), ("faults", wintypes.DWORD),
                        *((name, ctypes.c_size_t) for name in
                          ("peak", "rss", "quota_peak", "quota", "nonpaged_peak", "nonpaged",
                           "commit", "peak_commit", "private"))]
        info = Memory()
        info.size = ctypes.sizeof(info)
        ctypes.windll.kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        process = ctypes.windll.kernel32.GetCurrentProcess()
        query = ctypes.windll.psapi.GetProcessMemoryInfo
        query.argtypes = (wintypes.HANDLE, ctypes.POINTER(Memory), wintypes.DWORD)
        query.restype = wintypes.BOOL
        if not query(process, ctypes.byref(info), info.size):
            return None
        return {"rss": info.rss, "peak": info.peak}
    import resource
    return {"rss": None, "peak": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024}


def validate_release(root, database):
    start = perf_counter_ns()
    prior = publish_prior(*inherited_paths(root))
    release = research_release(prior, database)
    started = perf_counter_ns() - start
    db = release.store.connection
    native = Student(release)
    sample = db.execute("SELECT id,query,kind,source FROM knowledge ORDER BY signature LIMIT 1024").fetchall()
    id_times, key_times, view_times = [], [], []
    for row in sample:
        t0 = perf_counter_ns()
        result = native.knowledge_by_id(row[0])
        id_times.append(perf_counter_ns() - t0)
        if result["result"]["record_id"] != row[0]:
            raise ValueError("stable ID retrieval failed")
        t0 = perf_counter_ns()
        result = native.knowledge(row[1], kind=row[2], source=row[3])
        key_times.append(perf_counter_ns() - t0)
        if not result["result"]:
            raise ValueError("source-conditioned key lookup failed")
        t0 = perf_counter_ns()
        projected = native.typed_evidence(row[0])["result"]
        view_times.append(perf_counter_ns() - t0)
        if not projected or projected["record_id"] != row[0] or not projected["projected"]:
            raise ValueError(f"typed projection missing for {row[2]}")
    memory = memory_bytes()
    assert db.execute("PRAGMA quick_check").fetchone()[0] == "ok"
    sizes = db.execute("SELECT COUNT(*),COUNT(DISTINCT id),COUNT(DISTINCT signature) FROM knowledge").fetchone()
    assert sizes[0] == sizes[1] == sizes[2] == sum(release.store.counts().values())
    missing = db.execute("SELECT COUNT(*) FROM knowledge, json_each(body,'$.dependencies') AS dep "
                         "WHERE NOT EXISTS(SELECT 1 FROM knowledge AS target WHERE target.id=dep.value)").fetchone()[0]
    assert missing == 0
    actions = []
    receipt = release.receipt()
    for category in sorted(release.store.counts()):
        batches = {r["batch_id"] for r in release.store.receipts if r["category"] == category}
        representative = db.execute("SELECT id FROM knowledge WHERE category=? LIMIT 1", (category,)).fetchone()[0]
        before = native.typed_evidence(representative)
        dropped = research_release(prior, database, batches=release.store.batches - batches,
                                   db_hash=release.hashes["activation_db"])
        restored = research_release(prior, database, db_hash=release.hashes["activation_db"])
        try:
            after = Student(dropped).typed_evidence(representative)
            revert = Student(restored).typed_evidence(representative)
            assert after["result"] is None and before == revert
            actions.append({"category_revoked": category, "requested_removed_batches": len(batches),
                            "effective_removed_batches": len(release.store.batches - dropped.store.batches),
                            "absent": True, "exact_after_restore": True,
                            "evidence_trace_sha256": digest(before), "release_id_after_restore": restored.identity})
        finally:
            dropped.store.connection.close()
            restored.store.connection.close()
    def tally(column):
        return {key: number for key, number in db.execute(f"SELECT {column},COUNT(*) FROM knowledge GROUP BY {column}")}
    stats = {"active": sizes[0], "counts_by_kind": tally("kind"), "counts_by_origin": tally("origin"),
             "counts_by_source": tally("source"), "counts_by_profile": tally("language"),
             "counts_by_rights": tally("json_extract(body, '$.rights_state')"),
             "database_bytes": database.stat().st_size, "boot_ms": round(started / 1e6, 4),
             "id_lookup": distribution(id_times), "key_lookup": distribution(key_times),
             "interpreted_record": distribution(view_times), "process_memory_bytes": memory,
             "constraints": {"unique_ids": sizes[1], "unique_assertions": sizes[2], "missing_dependencies": missing},
             "native_model_calls": 0, "release": receipt, "ablation_restore": actions}
    release.store.connection.close()
    return stats


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--db", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    data = validate_release(args.root, args.db)
    write(args.out, data)
    print(json.dumps({k: data[k] for k in ("active", "database_bytes", "id_lookup", "interpreted_record")}))
