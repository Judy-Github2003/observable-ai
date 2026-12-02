"""Codex, 2026-12-02. Independent graph validation and provenance controls."""
from copy import deepcopy
import unittest

from scvc02.engine import Engine, entity, operator
from scvc02.teacher import Frame, Role
from solver01.validator import GraphValidator


def event(key, **roles):
    return {"kind": "event", "predicate": key, "roles": roles, "aspect": None}


def query(name="谁", typ="person"):
    return {"kind": "variable", "name": name, "type": typ}


def quantifier(body, *, role="agent", domain_type="person", ident="q:agent"):
    graph = operator("forall", entity("学生", domain_type), body)
    graph["binder"] = {"variable_id": ident, "role": role}
    return graph


class ValidatorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = Engine()
        cls.validator = GraphValidator(cls.engine.frame_contract)

    def setUp(self):
        self.person = entity("小王", "person")
        self.food = entity("梨", "fruit")
        self.graph = event("eat", agent=self.person, theme=self.food)
        self.evidence = ("OA:SCV2:TEACHER:FRAME:eat",)

    def check(self, code, graph, evidence=None, **options):
        result = self.validator.validate(graph, self.evidence if evidence is None else evidence, **options)
        self.assertFalse(result.complete)
        self.assertIn(code, [issue.code for issue in result.issues])
        return result

    def test_well_formed_event_is_complete(self):
        result = self.validator.validate(self.graph, self.evidence)
        self.assertTrue(result.complete)
        self.assertEqual(result.proof[-1].contract, "FRAME:eat")
        self.assertEqual(result.proof[-1].premises, (("roles", "agent"), ("roles", "theme")))
        self.assertEqual(result.proof[-1].evidence_scope, "candidate-wide")

    def test_missing_role_blocks_completion(self):
        result = self.check("MISSING_REQUIRED_ROLE", event("eat", agent=self.person))
        self.assertTrue(result.valid)

    def test_wrong_role_type_is_invalid(self):
        result = self.check("ROLE_TYPE_MISMATCH", event("eat", agent=self.food, theme=self.person))
        self.assertFalse(result.valid)

    def test_unknown_does_not_satisfy_positive_type(self):
        self.check("ROLE_TYPE_MISMATCH", event("eat", agent=self.person, theme=entity("X", "unknown")))

    def test_generic_entity_does_not_satisfy_food(self):
        self.check("ROLE_TYPE_MISMATCH", event("eat", agent=self.person, theme=entity("X", "entity")))

    def test_undeclared_role_rejected(self):
        self.check("UNDECLARED_ROLE", event("eat", agent=self.person, theme=self.food, place=self.food))

    def test_dangling_tree_edge_rejected(self):
        self.check("MALFORMED_ROLE_VALUE", event("eat", agent="missing", theme=self.food))

    def test_unknown_frame_rejected(self):
        self.check("UNKNOWN_FRAME", event("no-such-frame", agent=self.person))

    def test_empty_evidence_rejected(self):
        self.check("MISSING_GRAPH_EVIDENCE", self.graph, ())

    def test_wrong_frame_evidence_rejected(self):
        self.check("MISSING_FRAME_EVIDENCE", self.graph, ("OA:SCV2:TEACHER:FRAME:buy",))

    def test_imported_sense_ref_requires_witness(self):
        self.food["sense"] = "OA:EXAMPLE:SENSE:pear"
        self.check("MISSING_LEXICAL_SENSE_EVIDENCE", self.graph)

    def test_bad_uri_shape_rejected(self):
        self.check("MALFORMED_EVIDENCE_REFERENCE", self.graph, ("https://example.net",))

    def test_arity_mismatch_rejected(self):
        self.check("OPERATOR_ARITY", operator("negation", self.graph, self.graph))

    def test_unknown_operator_rejected(self):
        self.check("UNKNOWN_OPERATOR", operator("unknown", self.graph))

    def test_malformed_operand_kind_returns_issue(self):
        self.check("OPERATOR_OPERAND_TYPE", operator("negation", {"kind": []}),
                   (*self.evidence, "T:unary-scope:negation"))

    def test_scope_evidence_must_match_operator(self):
        self.check("MISSING_OPERATOR_EVIDENCE", operator("negation", self.graph),
                   (*self.evidence, "T:unary-scope:possible"))

    def test_embedded_operator_and_shared_dag(self):
        negated = operator("negation", self.graph)
        double_use = operator("and", self.graph, negated)
        result = self.validator.validate(double_use, (*self.evidence,
                                         "T:unary-scope:negation", "T:scope:and"))
        self.assertTrue(result.complete)
        self.assertEqual(result.proof[-1].premises, (("args", 0), ("args", 1)))

    def test_scope_cycle_rejected(self):
        loop = operator("negation", None)
        loop["args"][0] = loop
        self.check("SCOPE_CYCLE", loop, (*self.evidence, "T:unary-scope:negation"))

    def test_unbound_query_variable_rejected(self):
        self.check("UNSCOPED_QUERY_VARIABLE", event("eat", agent=query(), theme=self.food))

    def test_scoped_query_variable_accepted(self):
        wrapped = operator("question", event("eat", agent=query(), theme=self.food))
        result = self.validator.validate(wrapped, (*self.evidence, "T:question-variable"))
        self.assertTrue(result.complete)

    def test_polar_question_records_input_evidence(self):
        result = self.validator.validate(operator("question", self.graph), self.evidence,
                                         text="小王吃梨吗？")
        self.assertTrue(result.complete)
        self.assertIn("normalized-input", {step.evidence_scope for step in result.proof})

    def quantified_body(self, *, ident="q:agent", value_type="person"):
        agent = {"kind": "variable", "variable_id": ident, "type": value_type, "quantified": True}
        return event("eat", agent=agent, theme=self.food)

    def test_quantified_role_binds_typed_domain(self):
        result = self.validator.validate(quantifier(self.quantified_body()),
                                         (*self.evidence, "T:typed-quantifier"))
        self.assertTrue(result.complete)

    def test_quantifier_must_bind_declared_role(self):
        self.check("QUANTIFIER_ROLE_NOT_BOUND", quantifier(self.quantified_body(), role="theme"),
                   (*self.evidence, "T:typed-quantifier"))

    def test_quantified_type_intersection_checked(self):
        self.check("QUANTIFIER_DOMAIN_TYPE", quantifier(self.quantified_body(), domain_type="tool"),
                   (*self.evidence, "T:typed-quantifier"))

    def test_quantifier_does_not_cross_quotation(self):
        graph = quantifier(operator("quote", self.quantified_body()))
        self.check("DANGLING_VARIABLE", graph, (*self.evidence, "T:typed-quantifier", "T:quote"))

    def test_open_slot_metadata_must_match_actual_roles(self):
        self.check("INCONSISTENT_OPEN_SLOTS", {**self.graph, "missing_roles": ["agent"]})

    def test_live_scoped_relative_gap_retains_provenance(self):
        result = self.engine.parse("小王买了小李没读的书", diagnostic=True)
        chosen = result["candidates"][0]
        validation = self.validator.validate(chosen["graph"], chosen["evidence"],
                                             text=result["trace"]["normalized"])
        self.assertTrue(validation.complete, validation.issues)
        self.assertIn("RELATIVE_SCOPE:not_actual", {proof.contract for proof in validation.proof})

    def test_unlicensed_adjacent_source_remains_partial(self):
        parts = {"source": entity("果", "fruit"), "theme": entity("汁", "drink")}
        result = self.check("UNLICENSED_BARE_SOURCE_SPLIT", event("take", agent=self.person, **parts),
                            ("OA:SCV2:TEACHER:FRAME:take",), text="小王拿果汁")
        self.assertTrue(result.valid)

    def test_overt_source_is_not_penalized(self):
        graph = event("take", agent=self.person, source=entity("书柜", "furniture"),
                      theme=entity("书", "book"))
        self.assertTrue(self.validator.validate(graph, ("OA:SCV2:TEACHER:FRAME:take",),
                                                text="小王从书柜拿书").complete)

    def test_path_local_input_evidence_has_checked_offsets(self):
        graph = deepcopy(self.graph)
        graph["roles"]["theme"]["sense"] = "OA:EXAMPLE:SENSE:pear"
        value = "OA:EXAMPLE:SENSE:pear"
        result = self.validator.validate(graph, (*self.evidence, value), text="小王吃梨",
                                         witnesses={("roles", "theme"): {"refs": [value], "span": [3, 4],
                                                                         "surface": "梨"}})
        self.assertTrue(result.complete)
        self.assertIn("node-local-span", {step.evidence_scope for step in result.proof})

    def test_evidence_span_cannot_disagree_with_input(self):
        self.check("INVALID_EVIDENCE_SPAN", self.graph, text="小王吃梨",
                   witnesses={(): {"refs": list(self.evidence), "span": [0, 2], "surface": "梨"}})

    def test_source_frame_requires_native_witness(self):
        mapping = "OA:SCVC02:MAP:AS-SRL:example"
        observed = "OA:SC02:PREDICATE_OCCURRENCE:AS-SRL:example"
        frame = Frame("example", ("发现",), (Role("agent", ("person",)),), (mapping, observed))
        validator = GraphValidator(lambda key: frame if key == "example" else None)
        graph = event("example", agent=self.person)
        result = validator.validate(graph, (mapping,))
        self.assertIn("MISSING_NATIVE_FRAME_WITNESS", [issue.code for issue in result.issues])
        self.assertTrue(validator.validate(graph, (mapping, observed)).complete)

    def test_validator_budget_is_inconclusive(self):
        result = GraphValidator(self.engine.frame_contract, node_limit=1).validate(self.graph, self.evidence)
        self.assertTrue(result.valid)
        self.assertFalse(result.complete)
        self.assertIn("VALIDATION_BUDGET", [issue.code for issue in result.issues])


if __name__ == "__main__":
    unittest.main()
