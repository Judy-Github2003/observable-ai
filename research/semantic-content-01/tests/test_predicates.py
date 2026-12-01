"""Behavioral tests for SC01 Predicate Class materialization and binding.

Codex, 2026-12-01.
"""
import os
from pathlib import Path
import sys
import unittest

MODULE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MODULE.with_name("semantic-foundation-01")))

from sco.predicates import PredicateIndex, PredicateSense, check_compat, read_contracts
from sfo.inject import chart_module
from sfo.runtime_lexicon import FrameClass, LexicalClasses
from sfo.runtime_rules import entries
from tools.build_predicates import Defs, chart_controls


def native_path():
    configured = os.environ.get("SF01_GE03_ROOT") or os.environ.get("SC01_GE03_ROOT")
    if configured:
        return Path(configured)
    for parent in MODULE.parents:
        probe = parent / "build/grammar-engine-03/worktree/experiments/grammar-engine-03/student"
        if (probe / "chart.py").is_file():
            return probe
    raise FileNotFoundError("set SC01_GE03_ROOT to the frozen GE03 chart.py directory")


class PredicateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.chart = chart_module(native_path())
        cls.index = PredicateIndex()
        cls.teacher_defs = Defs(cls.chart.Reject)
        specs = [spec for spec in entries() if spec["family"] in {"subject", "active", "transfer", "placement"}]
        registered = []
        for spec in specs:
            operation = getattr(cls.teacher_defs, spec["operation"])
            def compose(args, op=operation, rule=spec):
                return cls.chart.Value(rule["lhs"], op(tuple(arg.data for arg in args), **rule["params"]))
            registered.append(cls.chart.Rule(spec["grammar_id"], spec["lhs"],
                              tuple(cls.chart.Slot(x) for x in spec["slots"]), compose,
                              source=tuple(spec["evidence_ids"]), effects=("READ_ONLY",), bindings=False))
        cls.rules = cls.chart.compile_rules(registered)

    def parse(self, text, index=None):
        overlay = self.index if index is None else index
        lexicon = LexicalClasses(self.chart, {"证书": "thing"})
        return self.chart.parse(text, [*lexicon.lattice(text), *overlay.lattice(self.chart, text)], self.rules, roots=("S",))

    def test_every_predicate_has_real_class_and_distinct_typed_identity(self):
        definitions = self.index.by_id
        self.assertGreaterEqual(len(definitions), 250)
        self.assertEqual(len({type(item) for item in definitions.values()}), len(definitions))
        for identity, item in definitions.items():
            self.assertIsInstance(item, PredicateSense)
            self.assertIsInstance(item, FrameClass)
            self.assertEqual(identity, item.value(0)["class_id"])
            self.assertTrue(item.contract.definition)
            self.assertTrue(item.value(0)["frame_contract"]["slots"])

    def test_every_contract_executes_true_typed_chart_positive_and_negative(self):
        for record in read_contracts():
            result = chart_controls(self.chart, record)
            self.assertEqual("OK", result["positive"]["status"], record.identity)
            self.assertNotEqual("OK", result["wrong_subject_type"]["status"], record.identity)

    def test_polysemy_selects_distinct_role_contracts_from_full_lattice(self):
        candidates = [edge for edge in self.index.lattice(self.chart, "泄漏") if edge.start == 0 and edge.end == 2]
        ids = {item.predicate_id for item in candidates}
        self.assertEqual(ids, {"OA:SC01:PRED:泄漏:disclose-secret", "OA:SC01:PRED:泄漏:leak-material"})
        spoken = self.parse("小明泄漏了报告")
        state = self.parse("水泄漏了")
        self.assertEqual("OK", spoken["status"])
        self.assertEqual("OK", state["status"])
        self.assertEqual(spoken["semantic_ir"]["data"]["predicate_class_id"], "OA:SC01:PRED:泄漏:disclose-secret")
        self.assertEqual(state["semantic_ir"]["data"]["predicate_class_id"], "OA:SC01:PRED:泄漏:leak-material")
        self.assertEqual(set(spoken["semantic_ir"]["data"]["roles"]), {"source", "information"})
        self.assertEqual(set(state["semantic_ir"]["data"]["roles"]), {"material"})

    def test_take_object_cannot_identify_payable_payer(self):
        question = self.parse("杯子支付了书")
        self.assertNotEqual("OK", question["status"])
        self.assertIn("predicate_type:payer:thing", str(question["rejections"]))
        signed = self.parse("小明支付了押金")
        # Without '押金' in the independent noun layer, the Predicate Class alone
        # cannot hallucinate a role filler.
        self.assertNotEqual("OK", signed["status"])

    def test_deleted_class_fails_and_restore_replays_without_changing_control(self):
        record = "OA:SC01:PRED:颁发:issue-certificate"
        request = "小明颁发了证书"
        self.assertIn(record, self.index.by_id)
        active = self.parse(request)
        revoked = self.parse(request, PredicateIndex(active_ids=set(self.index.by_id) - {record}))
        restored = self.parse(request, PredicateIndex())
        control = self.parse("小明捐赠了书")
        self.assertEqual("OK", active["status"])
        self.assertNotEqual("OK", revoked["status"])
        self.assertEqual(active["semantic_ir"], restored["semantic_ir"])
        self.assertEqual("OK", control["status"])

    def test_coordination_constraints_validate_every_member(self):
        sense = self.index.by_id["OA:SC01:PRED:邀请:invite-person"]
        accepted = {"members": [{"entity_type": "person"}, {"entity_type": "organization"}]}
        rejected = {"members": [*accepted["members"], {"entity_type": "thing"}]}
        self.assertTrue(check_compat(accepted, "invitee", sense.contract.signature()))
        self.assertFalse(check_compat(rejected, "invitee", sense.contract.signature()))
        self.assertFalse(check_compat(None, "invitee", sense.contract.signature()))
        self.assertFalse(check_compat(accepted, "agent", sense.contract.signature()))
