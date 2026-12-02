"""Codex, 2026-12-02. Synthetic oracle checks for real SQLite cursor and cache contracts."""
from functools import lru_cache
import json
import sqlite3
import unittest

from fda3.knowledge import SqlTap, SourceObserver, returned_primary_key


class TraceFixture:
    def __init__(self):
        self.nodes = {}
        self.events = []
        self.context = {"run_id": "synthetic-fixture"}

    def obj(self, kind, value, **extra):
        identity = "o" + str(len(self.nodes) + 1)
        self.nodes[identity] = (kind, value, extra)
        return identity

    def scope(self, scope, definition, **values):
        pass

    def event(self, name, inputs, outputs, **flags):
        self.events.append((name, inputs, outputs, flags))


class ActualSqlBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.trace = TraceFixture()
        self.obs = SourceObserver(self.trace, {"overlay": "a" * 64}, "fixture_epoch")
        self.db = sqlite3.connect(":memory:")
        self.db.execute("CREATE TABLE lexical(form, identity, category, evidence)")
        self.db.executemany("INSERT INTO lexical VALUES (?, ?, ?, ?)",
                            [("same", "sense-a", "N", "ref-a"), ("same", "sense-b", "N", "ref-b")])
        self.db.execute("PRAGMA query_only=1")
        self.spy = SqlTap(self.db, self.obs, "overlay", "a" * 64)
        self.obs.start("same", "test")
        self.template = "SELECT form,identity,category,evidence FROM lexical WHERE form IN (?) ORDER BY form,identity"

    def tearDown(self):
        self.db.close()

    def test_cursor_rows_distinguish_same_surface_different_source_ids(self):
        cursor = self.spy.execute(self.template, ["same"])
        self.assertEqual(self.obs.query_records[-1]["returned"], 0)
        first = next(cursor)
        self.assertEqual(first[1], "sense-a")
        self.assertEqual(self.obs.query_records[-1]["returned"], 1)
        self.assertFalse(self.obs.query_records[-1]["exhausted"])
        self.assertEqual(cursor.fetchall()[0][1], "sense-b")
        self.assertTrue(self.obs.query_records[-1]["exhausted"])
        a, b = self.obs.rows
        self.assertNotEqual(a["primary_key"], b["primary_key"])
        self.assertNotEqual(a["node"], b["node"])
        self.assertEqual(self.obs.finish()["returned_without_observed_use"], 2)

    def test_sql_zero_results_requires_exhaustion(self):
        cursor = self.spy.execute(self.template, ["absent"])
        self.assertFalse(self.obs.query_records[-1]["exhausted"])
        self.assertIsNone(cursor.fetchone())
        self.assertEqual(self.obs.finish()["exhausted_zero_results"], 1)

    def test_unrecognized_projection_does_not_create_pk(self):
        self.assertIsNone(returned_primary_key("SELECT body FROM knowledge", (), ("{}",)))
        row = ("x", json.dumps({"record_id": "key", "evidence_ids": ["ref"]}))
        self.assertEqual(returned_primary_key("SELECT query,body FROM knowledge WHERE 1", (), row),
                         ("knowledge", ("key",), ("key", "ref")))


class RuntimeCacheTests(unittest.TestCase):
    def test_true_hit_unknown_stale_and_refill(self):
        @lru_cache
        def actual(key):
            return (key,)

        trace = TraceFixture()
        obs = SourceObserver(trace, {}, "r1")
        obs.start("X", "cold")
        wrap = obs.cache(actual, "real_cache")
        wrap("X")
        wrap("X")
        self.assertEqual(obs.counters["cache/linked_hit"], 1)
        self.assertEqual([x[0] for x in trace.events], ["cache_fill", "cache_hit"])
        self.assertEqual(trace.events[1][3]["relation"], "CACHE_HIT_FROM")
        obs.release = "r2"
        wrap("X")
        self.assertEqual(obs.counters["CACHE_VERSION_MISMATCH"], 1)
        late = SourceObserver(TraceFixture(), {}, "r1")
        late.start("X", "late")
        late.cache(actual, "real_cache")("X")
        self.assertEqual(late.counters["CACHE_PROVENANCE_UNKNOWN"], 1)
        self.assertEqual(late.trace.events[-1][1], [])
        wrap.cache_clear()
        obs.release = "r1"
        self.assertEqual(obs.counters["cache/invalidated_entries"], 1)
        wrap("X")
        wrap("X")
        self.assertEqual(obs.counters["cache/linked_hit"], 2)


if __name__ == "__main__":
    unittest.main()
