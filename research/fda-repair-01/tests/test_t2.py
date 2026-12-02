"""Codex, 2026-12-02. Unit checks for the bounded T2 measurement contract."""
from ast import Assign, FunctionDef, ImportFrom, Module, Name, literal_eval, parse
from pathlib import Path
from types import ModuleType
from unittest.mock import patch
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1] / "patches/t2/sl02"
NOMINAL = ROOT / "nominal.py"


def assigned(node, prefix):
    return isinstance(node, Assign) and any(isinstance(t, Name) and t.id.startswith(prefix) for t in node.targets)


def measure_logic():
    """Load the actual pure rule without the frozen parser dependency graph."""
    tree = parse(NOMINAL.read_text(encoding="utf8"))
    rules = [node for node in tree.body if (
        isinstance(node, FunctionDef) and node.name.startswith(("_fr01_", "_china_cardinal"))
        or assigned(node, "_FR01_")
        or isinstance(node, ImportFrom) and node.module == "fractions"
    )]
    environment = {}
    exec(compile(Module(body=rules, type_ignores=[]), str(NOMINAL), "exec"), environment)
    return environment["_fr01_measure"]


ENGINE = ModuleType("scvc02.engine")
ENGINE.NUMBER = dict(zip("零一二两三四五六七八九十", (0, 1, 2, 2, 3, 4, 5, 6, 7, 8, 9, 10)))


def basic_cardinal(surface):
    # Model only the inherited scalar primitives these unit vectors exercise.
    if surface in ENGINE.NUMBER:
        return ENGINE.NUMBER[surface]
    if surface.startswith("十") and len(surface) == 2 and surface[1] in ENGINE.NUMBER:
        return 10 + ENGINE.NUMBER[surface[1]]
    if surface.isascii() and surface.isdigit():
        return int(surface)
    return None


ENGINE.number = basic_cardinal
MEASURE = measure_logic()


class ExactTypedMeasureTests(unittest.TestCase):
    def setUp(self):
        overlay = patch.dict(sys.modules, {"scvc02.engine": ENGINE})
        overlay.start()
        self.addCleanup(overlay.stop)

    def test_mixed_ten_thousand_and_hundred_million_scales(self):
        row = MEASURE("十二亿三千万元人民币")
        self.assertEqual(row, ("十二亿三千万元人民币", "amount", "CNY", (1230000000, 1), None))

    def test_fold_and_bounds_keep_distinct_type_metadata(self):
        self.assertEqual(MEASURE("二百倍"), ("二百倍", "quantity", "fold", (200, 1), None))
        self.assertEqual(MEASURE("五万以上"), ("五万以上", "quantity", "count", (50000, 1), "at-least"))

    def test_percentages_and_percentage_points_keep_exact_rationals(self):
        self.assertEqual(MEASURE("百分之十二点五")[2:4], ("percent", (25, 2)))
        self.assertEqual(MEASURE("12.5个百分点")[2:4], ("percentage-point", (25, 2)))

    def test_no_opaque_head_reclassification(self):
        negatives = ("几十万元", "二点百分之十二", "五万个支架", "二百倍了", "三亿亿", "一亿零", "多少份", "五", "三百人提交")
        for value in negatives:
            with self.subTest(value=value):
                self.assertIsNone(MEASURE(value))

    def test_nominal_dictionary_additions_have_narrow_distinct_identities(self):
        tree = parse((ROOT/"nominal_lexical.py").read_text(encoding="utf8"))
        node, = (item for item in tree.body if assigned(item, "_FR01_REVIEWED_NOUNS"))
        rows = literal_eval(node.value)
        self.assertEqual(len(rows), len({(surface, kind) for surface, kind, _ in rows}))
        self.assertTrue(all(definition.strip() and 1 < len(surface) < 8 for surface, _, definition in rows))


if __name__ == "__main__":
    unittest.main()
