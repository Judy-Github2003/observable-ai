"""Codex, 2026-12-02: exact offset and scope-direction regressions for R01."""
import unittest

from scvc02.scope import CONTRACTS, proposals


def semantic_slices(text):
    return {(item.operator, text[slice(*item.left)], text[slice(*item.right)])
            for item in proposals(text, 0, len(text))}


class ScopeProposalTests(unittest.TestCase):
    def test_conditional_truth_conditions_are_distinct(self):
        if_clause = semantic_slices("如果已经下雨，那么学生可能留下。")
        sufficient = semantic_slices("只要温度足够高，冰就会融化。")
        necessary = semantic_slices("只有完成作业，才能出去。")
        self.assertIn(("conditional", "已经下雨", "学生可能留下"), if_clause)
        self.assertIn(("sufficient_condition", "温度足够高", "冰就会融化"), sufficient)
        self.assertIn(("necessary_condition", "完成作业", "能出去"), necessary)
        self.assertNotIn(("necessary_condition", "完成作业", "出去"),
                         semantic_slices("只有完成作业，出去。"))

    def test_resumptive_necessary_keeps_modal_or_leaves_no_proposal(self):
        candidates = semantic_slices("只有完成任务，工人才可以进门。")
        self.assertIn(("necessary_condition", "完成任务", "工人才可以进门"), candidates)
        self.assertFalse(any(op == "necessary_condition" for op, _, _ in
                             semantic_slices("只有完成任务，人才培训开始了。")))

    def test_direction_of_postposed_causality(self):
        self.assertIn(("cause", "小王吃了咸菜", "小李喝牛奶"),
                      semantic_slices("小李喝牛奶，这是因为小王吃了咸菜。"))
        self.assertIn(("cause", "窗户开着", "空气变冷"),
                      semantic_slices("之所以空气变冷，是因为窗户开着。"))

    def test_time_and_purpose_keep_direction(self):
        self.assertIn(("temporal_order", "洗完杯子", "杯子干了"),
                      semantic_slices("洗完杯子以后，杯子干了。"))
        self.assertIn(("temporal_order", "焦距已经确定", "学生观察星星"),
                      semantic_slices("学生观察星星以前，焦距已经确定。"))
        self.assertIn(("purpose", "研究员留下来", "检查箱子"),
                      semantic_slices("为了检查箱子，研究员留下来。"))

    def test_quotation_delimiters_are_opaque_to_parent_rule(self):
        cited = "小李说「只要先下雨，小王就留在学校」"
        cases = (cited + "，因此听众留下。",
                 cited.replace("「", "（").replace("」", "）") + "，因此听众留下。")
        for text in cases:
            with self.subTest(text=text):
                operators = semantic_slices(text)
                self.assertNotIn("sufficient_condition", {op for op, _, _ in operators})
                self.assertIn(("cause", text.split("，因此")[0], "听众留下"), operators)

    def test_explicit_except_hypothesis_and_counterfactual(self):
        self.assertIn(("unless", "老师同意", "小王不去"),
                      semantic_slices("除非老师同意，否则小王不去。"))
        self.assertIn(("concession", "风一直刮", "学生也会进屋"),
                      semantic_slices("即便风一直刮，学生也会进屋。"))
        self.assertIn(("counterfactual", "门锁坏了", "管理员能进入"),
                      semantic_slices("要不是门锁坏了，管理员能进入。"))

    def test_lexical_borders_and_uncertain_overlap(self):
        self.assertFalse(semantic_slices("小王或许已经去学校"))
        ambiguous = semantic_slices("老师读书，同时学生背诗。")
        self.assertIn(("and", "老师读书", "学生背诗"), ambiguous)
        self.assertIn(("simultaneous", "老师读书", "学生背诗"), ambiguous)

    def test_local_subspan_keeps_absolute_offsets_and_source(self):
        whole = "老师说小周喝水，这是因为小马吃盐。"
        causal = [p for p in proposals(whole, 3, len(whole)) if
                  p.operator == "cause" and whole[slice(*p.right)] == "小周喝水"]
        self.assertEqual(len(causal), 1)
        self.assertEqual("小马吃盐", whole[slice(*causal[0].left)])
        self.assertTrue(causal[0].reverse)
        self.assertEqual("causal", causal[0].source_key)
        marker_bounds, = causal[0].marker_spans
        self.assertEqual("这是因为", whole[slice(*marker_bounds)])
        self.assertEqual(len({rule.identity for rule in CONTRACTS}), len(CONTRACTS))
        with self.assertRaises(ValueError):
            proposals(whole, 2, len(whole) + 1)


if __name__ == "__main__":
    unittest.main()
