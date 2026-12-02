"""Codex, 2026-12-02. Isolate the FR01 source rules from parser dependencies."""
from dataclasses import dataclass
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import ModuleType, SimpleNamespace
import sys
import unittest
from unittest.mock import patch


@dataclass(frozen=True)
class Choice:
    nominal: object
    span: tuple


@dataclass(frozen=True)
class Nominal:
    graph: dict
    certain: bool = True
    evidence: tuple = ()


helper = Path(__file__).resolve().parents[1] / "patches/t1/sl02/source_role_repair.py"
spec = spec_from_file_location("_fr01_t1_constraints", helper)
policy = module_from_spec(spec)
m = ModuleType("solver01.constraints")
m.RoleChoice = Choice
with patch.dict(sys.modules, {"solver01.constraints": m, spec.name: policy}):
    spec.loader.exec_module(policy)


def descriptor(name, kind="tool", *, certain=True):
    return Nominal({"kind": "entity", "name": name, "type": kind}, certain=certain)


def frame(key="take", optional=True):
    return SimpleNamespace(key=key, roles=(
        SimpleNamespace(name="agent", optional=False),
        SimpleNamespace(name="theme", optional=False, accepts=lambda graph: graph["type"] == "tool"),
        SimpleNamespace(name="source", optional=optional)))


class Work:
    exhausted = False

    def __init__(self, text, nominal_rows=()):
        self.text = text
        self.nominal_rows = nominal_rows
        self.queries = []

    def nominal(self, lo, hi):
        self.queries.append((lo, hi))
        return self.nominal_rows

    def pre(self, lo, end):
        if self.text[end-2:end] == "没有":
            return [(end, ()), (end-2, ("negation",))]
        return [(end, ())]

    def post(self, start, hi):
        return [(start, hi, None), (start+1, hi, "了")] if self.text[start] == "了" else [(start, hi, None)]

    def top_pivots(self, lo, hi, target):
        return (i for i in range(lo, hi) if self.text.startswith(target, i, hi))


class OptionalSourceTests(unittest.TestCase):
    def test_whole_grounded_theme_uses_same_input_spans(self):
        work = Work("同学拿铅笔", [descriptor("铅笔")])
        agent = (Choice(descriptor("同学", "person"), (0, 2)),)
        domains = {0: agent, 1: (Choice(descriptor("铅"), (3, 4)),),
                   2: (Choice(descriptor("笔"), (4, 5)),)}
        amended = policy.unsplit_theme(work, frame(), domains, "active", (2, 3))
        self.assertEqual(set(amended), {0, 1})
        self.assertEqual(amended[1][0].span, (3, 5))
        self.assertEqual(amended[1][0].nominal.graph["name"], "铅笔")
        self.assertIn("OA:FR01:T1:whole-theme", amended[1][0].nominal.evidence)
        self.assertIs(amended[0], agent)

    def test_required_source_never_removed(self):
        work = Work("同学拿铅笔", [descriptor("铅笔")])
        domains = {i: (Choice(descriptor("任意"), span),) for i, span in enumerate(((0, 2), (3, 4), (4, 5)))}
        self.assertIsNone(policy.unsplit_theme(work, frame(optional=False), domains, "active", (2, 3)))
        self.assertEqual(work.queries, [])

    def test_no_whole_witness_and_overlapping_controls(self):
        work = Work("同学拿铅笔", [descriptor("铅笔", certain=False), descriptor("铅笔", "location")])
        agent = (Choice(descriptor("同学", "person"), (0, 2)),)
        domains = {0: agent, 1: (Choice(descriptor("铅"), (3, 4)),),
                   2: (Choice(descriptor("笔"), (4, 5)),)}
        self.assertIsNone(policy.unsplit_theme(work, frame(), domains, "active", (2, 3)))
        self.assertEqual(work.queries, [(3, 5)])
        domains[1] = (Choice(descriptor("铅笔"), (3, 5)),)
        self.assertIsNone(policy.unsplit_theme(work, frame(), domains, "active", (2, 3)))
        self.assertEqual(work.queries, [(3, 5)])

    def test_explicit_marker_partitions_source_agent_theme_and_scope(self):
        phrase = "同学没有从办公室拿了纸张"
        work = Work(phrase)
        start = phrase.index("拿")
        layouts = list(policy.source_layouts(work, 0, len(phrase), start, start+1, frame()))
        self.assertEqual(len(layouts), 1)
        layout, = layouts
        self.assertEqual({k:phrase[a:b] for k,(a,b) in layout.slots},
                         {"agent":"同学", "source":"办公室", "theme":"纸张"})
        self.assertEqual((layout.aspect, layout.polarity), ("了", ("negation",)))

    def test_overt_direction_not_source_and_quotes_require_child_scope(self):
        for phrase in ("同学向门口拿纸张", "“同学从办公室拿纸张”"):
            work = Work(phrase)
            start = phrase.index("拿")
            self.assertEqual(list(policy.source_layouts(work, 0, len(phrase), start, start+1, frame())), [])


if __name__ == "__main__":
    unittest.main()
