"""Codex, 2026-12-02. Regressions for E3 observation evidence semantics."""
from dataclasses import dataclass
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from fda2.core import verify
from fda2.semantic import SemanticTap, compact_offsets, structured


class SemanticTraceTests(unittest.TestCase):
    def test_prediction_rejects_local_reference_fields(self):
        from tools.semantic_replay import cases

        with TemporaryDirectory() as tmp:
            path = Path(tmp, "source.jsonl")
            path.write_text(json.dumps({"id": "control", "text": "苹果", "local": {"target": "label"}}),
                            encoding="utf8")
            with self.assertRaisesRegex(ValueError, "Only prompt inputs"):
                list(cases(path, 0, 1, 0))

    def test_unicode_offsets_include_skipped_original_positions(self):
        raw = '甲 \u3000Ａ\n苹果？'
        compact, offsets = compact_offsets(raw, str.maketrans({'Ａ': 'A'}))
        self.assertEqual(compact, '甲A苹果？')
        self.assertEqual(offsets, [0, 3, 5, 6, 7])

    def test_private_views_preserve_shape_and_surface_limits(self):
        @dataclass
        class Candidate:
            graph: dict
            score: float

        row = Candidate({'roles': { 'subject': '某甲' }}, float('inf'))
        self.assertEqual(structured(row), {'graph': {'roles': {'subject': '某甲'}}, 'score': 'inf'})
        self.assertEqual(structured(list(range(25)))[-1], {'view_omitted_items': 1})

    def test_equal_values_from_distinct_calls_keep_distinct_occurrences(self):
        tap = SemanticTap('unit', {}, 'targeted')
        first = {'predicate': 'eat'}
        second = {'predicate': 'eat'}
        first_id = tap._value('argument', first)
        second_id = tap._value('argument', second)
        self.assertNotEqual(first_id, second_id)
        self.assertEqual(first_id, tap._value('argument', first))
        ports = {}
        out = tap._value('result', first, produced=True, ports=ports)
        tap.trace.event('returning same object', list(ports), [out], code='unit:test', ports=ports)
        self.assertNotEqual(first_id, out)
        self.assertEqual(ports, {first_id: 'same_runtime_object_prior_occurrence'})
        self.assertTrue(verify(tap.trace.snapshot())['ok'])

    def test_changed_runtime_object_creates_new_version(self):
        tap = SemanticTap('unit', {}, 'full')
        rows = {'status': 'prior'}
        old = tap._value('argument', rows)
        rows['status'] = 'later'
        ports = {}
        new = tap._value('result', rows, produced=True, ports=ports)
        self.assertNotEqual(old, new)
        self.assertEqual(tap.trace.nodes[old]['value'], {'status': 'prior'})
        self.assertEqual(tap.trace.nodes[new]['value'], {'status': 'later'})
        self.assertEqual(ports, {})


if __name__ == '__main__':
    unittest.main()
