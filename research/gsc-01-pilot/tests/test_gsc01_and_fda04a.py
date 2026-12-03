"""Independent unit tests for GSC-01-PILOT and FDA-04A (runs cleanly in portable unpacked ZIP).

Author: Antigravity (Gemini 4 Neon), 2026-12-03.
Reason: verify adapter provenance preservation, valency-free construction,
polarity/scope safety, negative rejection, independent validator fault detection,
zero-search D/D2 injection, FDA-04A 7-stage ledger, rule ablation/restoration,
trace on/off functional equivalence, and strict no-final-ACCEPT pilot invariants.
"""
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parents[1]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from fda04a.diagnose import diagnose  # noqa: E402
from fda04a.injection import FAULT_KINDS, build_reference_bundle, tamper_bundle  # noqa: E402
from fda04a.ledger import STAGES, build_ledger  # noqa: E402
from gsc01.adapter import adapt_tokens  # noqa: E402
from gsc01.polarity import analyze_negated_degree, analyze_predicate_polarity  # noqa: E402
from gsc01.runtime import predict  # noqa: E402
from gsc01.validator import validate_structure  # noqa: E402


def _toks(specs):
    """Build realistic SSE-02 adapted token dicts from (surface, pos_cands, ctx_pos, extra) tuples."""
    out = []
    offset = 0
    for i, item in enumerate(specs):
        surf, cands, ctx = item[:3]
        extra = item[3] if len(item) > 3 else {}
        end = offset + len(surf)
        senses = [{"sense_id": f"TEST:{surf}:{p}", "pos": p, "source": "TEST",
                   "semantic_type": extra.get("semantic_type")} for p in cands]
        out.append({
            "id": f"t{i}", "surface": surf, "span": [offset, end],
            "lexeme_id": f"sse:lexeme:test:{i}",
            "sense_candidates": senses,
            "pos_candidates": list(cands),
            "pos_lexical_top1": ctx,
            "pos_contextual": ctx,
            "pos_confidence": 0.9,
            "pos_selected": "LEGACY_SHOULD_BE_STRIPPED",
            "pos_route": "dictionary_grounded",
        })
        offset = end
    return "".join(x[0] for x in specs), out


def _fake_stem_lookup(word):
    known = {
        "牢靠": {"attested": True, "pos": ["ADJ"], "sense_ids": ["LEX:牢靠:ADJ"]},
        "够": {"attested": True, "pos": ["ADJ", "ADV", "VERB"], "sense_ids": ["LEX:够:ADV"]},
        "太": {"attested": True, "pos": ["ADV"], "sense_ids": ["LEX:太:ADV"]},
        "稳定": {"attested": True, "pos": ["ADJ"], "sense_ids": ["LEX:稳定:ADJ"]},
    }
    return known.get(word, {"attested": False, "pos": [], "sense_ids": []})


class TestGSC01AndFDA04A(unittest.TestCase):
    def test_adapter_preserves_spans_and_strips_legacy_pos(self):
        raw, sse_toks = _toks([("小王", ["PROPN"], "PROPN"), ("查验", ["VERB"], "VERB"), ("堤坝", ["NOUN"], "NOUN")])
        adapted = adapt_tokens(raw, sse_toks)
        self.assertEqual([t["span"] for t in adapted], [[0, 2], [2, 4], [4, 6]])
        self.assertTrue(all(t["pos_selected"] is None for t in adapted))
        self.assertEqual(adapted[1]["sense_refs"], ["TEST:查验:VERB"])

    def test_valency_free_unregistered_verb_and_modifiers(self):
        raw, sse_toks = _toks([
            ("调查组", ["NOUN"], "NOUN"),
            ("曾", ["ADV"], "ADV"),
            ("实地", ["ADV", "ADJ"], "ADV"),
            ("查验", ["VERB"], "VERB"),
            ("堤坝", ["NOUN"], "NOUN"),
        ])
        res = predict({"id": "T1", "text": raw, "tokens": [t["surface"] for t in sse_toks]},
                      env=None, arm="A", compat=False, observe=True, adapted_tokens=sse_toks)
        self.assertEqual(res["admission"]["gsc_structural_verdict"], "COMPLETE_CLAUSE")
        self.assertTrue(res["admission"]["gsc_complete_claim"])
        self.assertFalse(res["admission"]["gsc_grants_final_accept"])
        self.assertEqual(res["admission"]["status"], "UNRESOLVED")
        self.assertEqual(res["admission"]["world_fact_writes"], 0)
        self.assertEqual(res["admission"]["def_invocations"], 0)
        core = res["selected_structure"]["core"]
        self.assertEqual((core["kind"], core["subject"]["head"], core["predicate"]["head"], [o["head"] for o in core["objects"]]),
                         ("TRANSITIVE", "调查组", "查验", ["堤坝"]))
        mods = {(m["target_head"], m["kind"], m["value"]) for m in res["modifiers"]}
        self.assertEqual(mods, {("查验", "TIME", "曾"), ("查验", "MANNER", "实地")})

    def test_polarity_and_scope_safety(self):
        # 1. Word-internal negation with attested stem (不牢靠 -> 牢靠:ADJ)
        p_ok = analyze_predicate_polarity("不牢靠", "ADJ", stem_lookup=_fake_stem_lookup)
        self.assertEqual(p_ok["status"], "NEGATED")
        self.assertEqual(p_ok["scope"], "NEGATION")

        # 2. Lexicalized noun starting with 不 (不锈钢 -> NEVER negated!)
        self.assertIsNone(analyze_predicate_polarity("不锈钢", "NOUN", stem_lookup=_fake_stem_lookup))

        # 3. Unattested 不-prefixed predicate -> SCOPE_UNKNOWN (never affirmative fact!)
        p_unk = analyze_predicate_polarity("不某某", "ADJ", stem_lookup=_fake_stem_lookup)
        self.assertEqual(p_unk["status"], "SCOPE_UNKNOWN")
        self.assertFalse(p_unk["confirmed"])

        # 4. Split degree-negation (不够稳固)
        dn = analyze_negated_degree("不够", stem_lookup=_fake_stem_lookup)
        self.assertIsNotNone(dn)
        self.assertEqual(dn["scope"], "NEGATION")

        raw, sse_toks = _toks([
            ("仓库", ["NOUN"], "NOUN"), ("的", ["PART"], "PART"), ("控制器", ["NOUN"], "NOUN"),
            ("不够", ["ADV", "ADJ"], "ADV"), ("稳固", ["ADJ"], "ADJ"),
        ])
        res = predict({"id": "T2", "text": raw, "tokens": [t["surface"] for t in sse_toks]},
                      env=None, arm="A", compat=False, observe=False, adapted_tokens=sse_toks)
        self.assertIn("NEGATION", {s["kind"] for s in res["scopes"]})
        self.assertEqual(res["selected_structure"]["core"]["commitment"], "non_asserted")
        self.assertIn(("稳固", "DEGREE", "不够"), {(m["target_head"], m["kind"], m["value"]) for m in res["modifiers"]})

        # 5. Volition (我想购买桂花) is non_asserted and NOT asserted as occurred
        raw_v, toks_v = _toks([("我", ["PRON"], "PRON"), ("想", ["AUX", "VERB"], "AUX"),
                               ("购买", ["VERB"], "VERB"), ("桂花", ["NOUN"], "NOUN")])
        res_v = predict({"id": "T3", "text": raw_v, "tokens": [t["surface"] for t in toks_v]},
                        env=None, arm="A", compat=False, observe=False, adapted_tokens=toks_v)
        self.assertIn("VOLITION", {s["kind"] for s in res_v["scopes"]})
        self.assertEqual(res_v["selected_structure"]["core"]["commitment"], "non_asserted")

        # 6. 不锈钢是材料 -> COPULA with NO NEGATION scope
        raw_s, toks_s = _toks([("不锈钢", ["NOUN"], "NOUN"), ("是", ["VERB"], "VERB"), ("材料", ["NOUN"], "NOUN")])
        res_s = predict({"id": "T4", "text": raw_s, "tokens": [t["surface"] for t in toks_s]},
                        env=None, arm="A", compat=False, observe=False, adapted_tokens=toks_s)
        self.assertNotIn("NEGATION", {s["kind"] for s in res_s["scopes"]})
        self.assertEqual(res_s["selected_structure"]["core"]["kind"], "COPULA")

    def test_negatives_and_phrase_vs_spurious_clause(self):
        # Phrase only: 小王的苹果
        raw, toks = _toks([("小王", ["PROPN"], "PROPN"), ("的", ["PART"], "PART"), ("苹果", ["NOUN"], "NOUN")])
        r = predict({"id": "N1", "text": raw, "tokens": [t["surface"] for t in toks]},
                    env=None, arm="A", compat=False, adapted_tokens=toks)
        self.assertEqual(r["admission"]["gsc_structural_verdict"], "PHRASE_ONLY")
        self.assertFalse(r["admission"]["gsc_complete_claim"])

        # Phrase with classical secondary VERB on noun: 桌子上的旧书
        raw2, toks2 = _toks([
            ("桌子", ["NOUN"], "NOUN"), ("上", ["NOUN"], "NOUN"), ("的", ["PART"], "PART"),
            ("旧", ["ADJ", "NOUN"], "ADJ"), ("书", ["NOUN", "VERB"], "NOUN"),
        ])
        r2 = predict({"id": "N2", "text": raw2, "tokens": [t["surface"] for t in toks2]},
                     env=None, arm="A", compat=False, adapted_tokens=toks2)
        self.assertEqual(r2["admission"]["gsc_structural_verdict"], "PHRASE_ONLY")
        self.assertFalse(r2["admission"]["gsc_complete_claim"])

        # Missing subject: 购买了苹果
        raw3, toks3 = _toks([("购买", ["VERB"], "VERB"), ("了", ["PART"], "PART"), ("苹果", ["NOUN"], "NOUN")])
        r3 = predict({"id": "N3", "text": raw3, "tokens": [t["surface"] for t in toks3]},
                     env=None, arm="A", compat=False, adapted_tokens=toks3)
        self.assertEqual(r3["admission"]["gsc_structural_verdict"], "MISSING_SUBJECT")
        self.assertFalse(r3["admission"]["gsc_complete_claim"])

        # Wrong word order: 苹果小王购买了 (PROPN 小王 must not merge into bare noun attr!)
        raw4, toks4 = _toks([
            ("苹果", ["NOUN"], "NOUN"), ("小王", ["PROPN", "NOUN"], "PROPN", {"semantic_type": "person"}),
            ("购买", ["VERB"], "VERB"), ("了", ["PART"], "PART"),
        ])
        r4 = predict({"id": "N4", "text": raw4, "tokens": [t["surface"] for t in toks4]},
                     env=None, arm="A", compat=False, adapted_tokens=toks4)
        self.assertFalse(r4["admission"]["gsc_complete_claim"])

    def test_zero_search_d_and_all_12_d2_faults(self):
        raw, sse_toks = _toks([
            ("队长", ["NOUN"], "NOUN"), ("没有", ["ADV"], "ADV"),
            ("隐瞒", ["VERB"], "VERB"), ("事实", ["NOUN"], "NOUN"),
        ])
        tokens = adapt_tokens(raw, sse_toks)
        spec = [
            "gsc-clause-svo",
            ["gsc-np-atom", [0, "N", "NOUN"]],
            ["gsc-vp-obj",
             ["gsc-v-neg", [1, "NEG", "ADV"], ["gsc-v-verb", [2, "VERB", "VERB"]]],
             ["gsc-np-atom", [3, "N", "NOUN"]]],
        ]
        bundle = build_reference_bundle(tokens, spec, stem_lookup=_fake_stem_lookup)
        base_row = {"id": "D-UNIT", "text": raw, "tokens": [t["surface"] for t in tokens]}

        d_res = predict(base_row | bundle, env=None, arm="D", compat=False, observe=True, adapted_tokens=sse_toks)
        self.assertTrue(d_res["structural_validation"]["valid"])
        self.assertEqual(d_res["evidence"]["search_attempts"], 0)
        self.assertTrue(d_res["evidence"]["bypassed_search"])

        for fault in FAULT_KINDS:
            bad = tamper_bundle(bundle, fault)
            d2_res = predict(base_row | bad, env=None, arm="D2", compat=False, observe=True, adapted_tokens=sse_toks)
            self.assertFalse(d2_res["structural_validation"]["valid"], f"D2 fault {fault} was not rejected!")
            self.assertEqual(d2_res["evidence"]["search_attempts"], 0)
            self.assertTrue(d2_res["evidence"]["bypassed_search"])

    def test_fda04a_ledger_ablation_and_trace_parity(self):
        raw, sse_toks = _toks([
            ("作者", ["NOUN"], "NOUN"), ("修订", ["VERB"], "VERB"),
            ("过", ["PART"], "PART"), ("讲义", ["NOUN"], "NOUN"),
        ])
        row = {"id": "F1", "text": raw, "tokens": [t["surface"] for t in sse_toks]}
        off = predict(row, env=None, arm="A", compat=False, observe=False, adapted_tokens=sse_toks)
        on = predict(row, env=None, arm="A", compat=False, observe=True, adapted_tokens=sse_toks)
        # Strict functional equivalence between trace OFF and trace ON
        self.assertEqual(off["trace_id"], on["trace_id"])
        # Unobserved result -> RECORD_MISSING (absence of observation != absence of capability)
        self.assertEqual(diagnose(off)["execution_diagnosis"]["code"], "RECORD_MISSING")
        # Observed result -> 7-stage ledger
        ledger = on["observation"]["fda04a_ledger"]
        self.assertEqual(ledger["stage_count"], len(STAGES))
        self.assertTrue(ledger["capture_complete"])

        # Rule ablation + restoration
        abl = predict(row, env=None, arm="A", disabled_rules=("gsc-vp-obj",), compat=False, observe=True, adapted_tokens=sse_toks)
        restored = predict(row, env=None, arm="A", disabled_rules=(), compat=False, observe=True, adapted_tokens=sse_toks)
        self.assertFalse(abl["admission"]["gsc_complete_claim"])
        self.assertEqual(diagnose(abl)["execution_diagnosis"]["code"], "DISABLED_RULE_BLOCKED")
        self.assertEqual(restored["trace_id"], on["trace_id"])


if __name__ == "__main__":
    unittest.main()
