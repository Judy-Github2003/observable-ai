"""Codex, 2026-12-02: development controls and causal study for explicit conversion."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import statistics
import sys
from time import perf_counter
from unittest import TestCase, main as unittest_main

from scv2.engine import Engine, canonical
from scv2.inference import Derivation, Deriver
from scv2.realization import realize


RAW = (
    ("小明吃苹果", "eat"), ("苹果被小明吃了", "eat"),
    ("小红把苹果放在桌上", "place"), ("小明吃了三个红苹果", "eat"),
    ("如果小明吃苹果，那么小红喝水", "conditional"),
    ("小明可能没吃苹果", "possible"), ("苹果谁吃了", "question"),
    ("小明交给小红一本书", "give"), ("学生阅读书籍", "read"),
    ("小明说：“小红吃苹果”", "reported"), ("小明吃苹果并且小红喝水", "and"),
    ("张老师在教室", "located"), ("知更鸟看见了驯鹿", "see"),
    ("研究员把明信片交给了博士", "give"), ("我想问酒店的价格", "request"),
    ("海港公司的股权被法院冻结", "freeze"), ("我在读的书被小红拿走了", "remove"),
)


def top(graph):
    return (graph or {}).get("predicate", (graph or {}).get("operator"))


def summarize(text, result):
    trace = result["trace"]
    chosen = result["candidates"][0] if result["graph"] is not None else {}
    return {"input": text, "status": result["status"], "graph": result["graph"],
            "chosen_evidence": chosen.get("evidence", []), "operations": {
                branch["route"]: branch["operations"] for branch in trace.get("branches", ())},
            "candidate_count": len(result["candidates"]), "budget_exhausted": trace.get("budget_exhausted", False)}


class Contracts(TestCase):
    def setUp(self):
        self.engine = Engine()

    def test_voices_are_role_equivalent(self):
        for route in ("a", "b", "joint"):
            with self.subTest(route=route):
                active = self.engine.parse("小明吃了苹果", route)
                passive = self.engine.parse("苹果被小明吃了", route)
                disposal = self.engine.parse("小明把苹果吃了", route)
                self.assertEqual(active["status"], "RESOLVED")
                self.assertEqual(passive["status"], "RESOLVED")
                self.assertEqual(disposal["status"], "RESOLVED")
                self.assertEqual(canonical(active["graph"]), canonical(passive["graph"]))
                self.assertEqual(canonical(active["graph"]), canonical(disposal["graph"]))

    def test_search_traces_differ(self):
        a = self.engine.parse("小明吃苹果", "a", trace=True)
        b = self.engine.parse("小明吃苹果", "b", trace=True)
        self.assertEqual(canonical(a["graph"]), canonical(b["graph"]))
        self.assertIn("chart_daughter", a["trace"]["branches"][0]["operations"])
        self.assertIn("graph_span_split", b["trace"]["branches"][0]["operations"])
        self.assertNotIn("chart_daughter", b["trace"]["branches"][0]["operations"])

    def test_scope_does_not_write_and_assertion_does(self):
        session = self.engine.session()
        for text in ("小红没吃苹果", "小红可能吃苹果", "小红吃苹果吗",
                     "如果小红吃苹果，小明就喝水", "小明说：“小红吃苹果”", "请小红吃苹果"):
            with self.subTest(text=text):
                out = session.turn(text)
                self.assertEqual(out["status"], "RESOLVED")
                self.assertEqual(out["state"]["revision_after"], 0)
        out = session.turn("小明吃苹果")
        self.assertEqual(out["state"]["revision_after"], 1)
        self.assertEqual(session.turn("小明吃什么")["answer"], "苹果")
        self.assertFalse(out["state"]["verified_world_write"])

    def test_partial_search_cannot_commit(self):
        session = self.engine.session(budget=1)
        out = session.turn("小明吃苹果")
        self.assertEqual(out["status"], "PARTIAL")
        self.assertEqual(out["state"]["revision_after"], 0)

    def test_explicit_state_chain_and_cycle(self):
        session = self.engine.session()
        self.assertEqual(session.turn("苹果在盒子里")["status"], "RESOLVED")
        self.assertEqual(session.turn("盒子里在教室")["status"], "RESOLVED")
        out = session.turn("苹果在哪里")
        self.assertEqual(out["answer"], "盒子里")
        chain, status = session.deriver.locate(session.relations.values(), "苹果")
        self.assertEqual((chain, status), (("盒子里", "教室"), "complete"))
        cyclic = (Derivation("test", "location", "甲", "乙"), Derivation("test", "location", "乙", "甲"))
        self.assertEqual(Deriver.locate(cyclic, "甲"), ((), "cycle"))

    def test_unknown_type_does_not_gain_spurious_truth(self):
        session = self.engine.session()
        out = session.turn("桌子吃苹果")
        self.assertNotEqual(out["status"], "RESOLVED")
        self.assertEqual(out["state"]["revision_after"], 0)

    def test_trace_toggle_and_reversal(self):
        for text in ("苹果被小明吃了", "小明可能没吃苹果", "小明交给小红一本书"):
            off = self.engine.parse(text, trace=False)
            on = self.engine.parse(text, trace=True)
            self.assertEqual(off["status"], on["status"])
            self.assertEqual(canonical(off["graph"]), canonical(on["graph"]))
            generation = realize(on["graph"])
            self.assertTrue(generation)
            self.assertEqual(canonical(self.engine.parse(generation)["graph"]), canonical(on["graph"]))


def study(args):
    engine = Engine(args.db, overlay=args.overlay)
    manifests = {}
    rows = []
    disabled_sets = (("full", ()), ("teacher_off", ("teacher",)), ("scope_off", ("scope",)),
                     ("source_off", ("sources",)), ("hownet_off", ("HOWNET",)),
                     ("ud_off", ("UD",)), ("srl_off", ("AS-SRL",)))
    for variant, disabled in disabled_sets:
        parser = Engine(args.db, disabled, args.overlay) if disabled else engine
        rows.append({"arm": variant, "samples": [
            {**summarize(t, parser.parse(t)), "expected_predicate_or_operator": target}
            for t, target in RAW]})
        if parser is not engine and parser.sources:
            parser.sources.close()
    matrices = {}
    for arm in ("a", "b", "joint"):
        for budget in (64, 256, 2048):
            results = []
            latency = []
            for t, target in RAW:
                start = perf_counter()
                parsed = engine.parse(t, arm, budget)
                latency.append(1000 * (perf_counter() - start))
                results.append((parsed["status"], top(parsed["graph"]) == target, parsed["trace"]["used"]))
            matrices[f"{arm}:{budget}"] = {
                "cases": len(results), "statuses": dict(Counter(x[0] for x in results)),
                "expected_resolved": sum(s == "RESOLVED" and ok for s, ok, _ in results),
                "median_work": statistics.median(x[2] for x in results),
                "median_ms": statistics.median(latency), "max_ms": max(latency)}
    for path in (args.db, args.overlay):
        if path:
            with Path(path).open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            manifests[Path(path).name] = {"bytes": Path(path).stat().st_size, "sha256": digest}
    result = {"origin": "TEACHER_CURATED development controls", "manifests": manifests,
              "budget_matrix": matrices, "source_ablation": rows,
              "runtime_model_providers": 0, "scope": "research_only"}
    Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "study":
        parser = argparse.ArgumentParser(prog="study")
        parser.add_argument("--db")
        parser.add_argument("--overlay")
        parser.add_argument("--out", required=True)
        study(parser.parse_args(sys.argv[2:]))
    else:
        unittest_main()
