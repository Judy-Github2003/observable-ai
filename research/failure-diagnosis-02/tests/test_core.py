"""Codex, 2026-12-02. Check malformed data, bounded scope and causal controls."""
import copy
import tempfile
import unittest
from pathlib import Path

from fda2.causal import Trial, assess
from fda2.coordinates import correspondence, from_utf16
from fda2.core import Trace, digest, explain, match_status, verify, walk, walk_linked
from fda2.stream import check_file, replay


SHA = "a" * 64
CODE = {"symbol": "test.op", "sha256": SHA}


def context():
    return {"input_sha256": digest("甲"), "runtime_sha256": SHA, "code_versions": {"test.op": SHA}}


def reseal(value):
    value.pop("sha256", None)
    return {**value, "sha256": digest(value)}


class EvidenceTest(unittest.TestCase):
    def simple(self):
        trace = Trace("a", context())
        source = trace.obj("input", "甲", retain=True, occurrence={"turn": 0})
        work = trace.obj("state", "甲", occurrence={"turn": 1})
        final = trace.obj("output", [])
        first = trace.event("lookup", [source], [work], code=CODE, status="failed", reason="no-record")
        trace.event("plan", [work], [final], code=CODE, status="blocked", reason="no-premise")
        return trace, source, final, first

    def test_forward_backward_and_minimal_frontier(self):
        trace, source, final, first = self.simple()
        graph = trace.snapshot()
        self.assertEqual(graph["nodes"][0]["content_sha256"], graph["nodes"][1]["content_sha256"])
        self.assertNotEqual(graph["nodes"][0]["id"], graph["nodes"][1]["id"])
        self.assertEqual(trace.validate()["evidence_gaps"], {})
        self.assertIn(final, {row["id"] for row in walk(graph, source, forward=True)["items"]})
        self.assertIn(source, {row["id"] for row in walk(graph, final)["items"]})
        self.assertEqual([first], [row["id"] for row in explain(graph, final)["frontier"]])

    def test_version_and_context_pin(self):
        trace, *_ = self.simple()
        graph = trace.snapshot()
        with self.assertRaisesRegex(ValueError, "pin differs"):
            verify(graph, expected={"runtime_sha256": "b" * 64})
        graph["events"][0]["code_sha256"] = "b" * 64
        with self.assertRaisesRegex(ValueError, "code version"):
            verify(reseal(graph))

    def test_dropped_edge_and_event(self):
        trace, *_ = self.simple()
        graph = trace.snapshot()
        graph["edges"].pop()
        with self.assertRaisesRegex(ValueError, "missing declared edge"):
            verify(reseal(graph))
        graph = trace.snapshot()
        graph["events"].pop()
        with self.assertRaisesRegex(ValueError, "edge"):
            verify(reseal(graph))

    def test_dangling_input_duplicate_and_tampered_content(self):
        trace, *_ = self.simple()
        graph = trace.snapshot()
        graph["nodes"].append(copy.deepcopy(graph["nodes"][0]))
        with self.assertRaisesRegex(ValueError, "duplicate object"):
            verify(reseal(graph))
        graph = trace.snapshot()
        graph["nodes"].pop(0)
        with self.assertRaisesRegex(ValueError, "dangling event port"):
            verify(reseal(graph))
        graph = trace.snapshot()
        graph["nodes"][0]["value"] = "乙"
        with self.assertRaisesRegex(ValueError, "trace content hash"):
            verify(graph)
        with self.assertRaisesRegex(ValueError, "payload differs"):
            verify(reseal(graph))

    def test_scope_termination_reference_and_negative_match(self):
        trace = Trace("limits", context())
        base = dict(completed=True, exhausted=True, limited=False, captured=True, comparable=True)
        checks = [
            ({}, "NO_MATCH_IN_DECLARED_DOMAIN"),
            ({"exhausted": False, "limited": True}, "SEARCH_LIMITED"),
            ({"captured": False, "drops": 3}, "TRACE_INCOMPLETE"),
            ({"exhausted": None}, "UNLOCALIZED"),
            ({"comparable": False}, "REFERENCE_INCOMPARABLE"),
            ({"completed": False, "exhausted": False, "reason": "NOT_EXECUTED"}, "NOT_EXECUTED"),
        ]
        for index, (change, status) in enumerate(checks):
            name = str(index)
            trace.scope(name, "actual enumerator", **(base | change))
            self.assertEqual(status, match_status(trace.scopes[name], []))
            self.assertEqual("MATCH_OBSERVED", match_status(trace.scopes[name], [1]))
        trace.validate()
        trace.scope("bad", "invalid", **(base | {"drops": 1}))
        with self.assertRaisesRegex(ValueError, "despite drops"):
            trace.validate()

    def test_join_across_processes_and_cache_source(self):
        a, _, final, _ = self.simple()
        other = Trace("b", context())
        pin = other.import_object("a", a.nodes[final])
        cache = other.obj("cache_value", [], occurrence={"turn": 2, "branch": "query"})
        other.event("cache.hit", [pin], [cache], code=CODE, relation="state_read")
        self.assertEqual({"external/unresolved": 1}, other.validate()["evidence_gaps"])
        receipts = [other.snapshot(), a.snapshot()]
        self.assertIn(final, {row["id"] for row in walk_linked(receipts, "b", cache)["items"]})
        self.assertIn(cache, {row["id"] for row in walk_linked(receipts, "a", final, forward=True)["items"]})

    def test_no_rewrite_or_backward_time(self):
        trace = Trace("a", context())
        a, b = (trace.obj("state", x) for x in ("a", "b"))
        with self.assertRaisesRegex(ValueError, "in place"):
            trace.event("loop", [a], [a], code=CODE)
        trace.event("future", [a], [b], code=CODE)
        trace.event("prior", [b], [a], code=CODE)
        with self.assertRaisesRegex(ValueError, "cycle"):
            trace.validate()

    def test_source_span_surrogate_and_composition(self):
        self.assertEqual((1, 2), from_utf16("甲😀乙", (1, 3)))
        with self.assertRaises(ValueError):
            from_utf16("甲😀乙", (1, 2))
        edits = correspondence("Ａe\u0301 苹果", "Aé苹果")["segments"]
        self.assertEqual(edits[0], {"kind": "replace", "raw": [0, 4], "normalized": [0, 2], "pointwise": False})

    def test_file_sha_and_registered_replay(self):
        import json
        trace, *_ = self.simple()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "trace.json")
            path.write_text(json.dumps(trace.snapshot()), encoding="utf8")
            self.assertEqual(1, check_file(path)["runs"])
            with self.assertRaisesRegex(ValueError, "file hash"):
                check_file(path, expected_sha256=SHA)
        self.assertTrue(replay(len, "abc", expected_input=digest("abc"), expected_output=digest(3))["equal"])

    def test_bundled_schema_positive_and_missing_property(self):
        import json
        from fda2.schema import validate
        path = Path(__file__).resolve().parents[1] / "contracts/provenance.schema.json"
        schema = json.loads(path.read_bytes())
        trace, *_ = self.simple()
        value = trace.snapshot()
        self.assertTrue(validate(value, schema))
        value["events"][0].pop("operation")
        with self.assertRaisesRegex(TypeError, "required property"):
            validate(value, schema)

    def test_causal_requires_held_controls(self):
        from dataclasses import replace
        attempts = [Trial.observed(label, {}, out, label, target=bool(out)) for label, out in (
            ("baseline", None), ("treatment", "yes"), ("sham", None), ("restore", None), ("negative", None))]
        arguments = dict(cause="COMPOSITION_FAILURE", local=True, definition="local fixture")
        self.assertEqual("CAUSAL_LOCAL", assess(*attempts, **arguments)["grade"])
        attempts[3] = replace(attempts[3], output_sha256=digest("wrong"))
        self.assertIn("RESTORE_MISMATCH", assess(*attempts, **arguments)["failures"])


if __name__ == "__main__":
    unittest.main()
