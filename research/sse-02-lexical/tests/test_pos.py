"""Codex, 2026-12-03. Test POS ranking, abstention and separation from syntax."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sse02.pos import PosModel, finalize, guarded_context, parameter


def token(surface, tag="X", *other):
    return dict(surface=surface, span=[0,len(surface)], pos_candidates=[tag,*other], preferred_pos=tag,
                sense_candidates=[],pos_selected=None)


class TestIndependentPOS(unittest.TestCase):
    def test_rank_and_certification_are_independent(self):
        starter=PosModel({"回复":{"NOUN":5,"VERB":7}},{
            parameter("VERB","prev:PRON"):0.8,parameter("NOUN","prev:PRON"):-0.4})
        original=[token("我","PRON"),token("回复","NOUN","VERB")]
        lexical=starter.analyze(original,mode="trained")
        self.assertEqual(lexical[-1]["pos_lexical_top1"],"NOUN")
        self.assertEqual(lexical[-1]["pos_contextual"],"VERB")
        self.assertIsNone(lexical[-1]["pos_selected"])
        self.assertEqual(finalize(lexical,["NOUN","NOUN"],False)[-1]["pos_selected"],"VERB")
        licensed=finalize(lexical,["PRON","NOUN"],True)[-1]
        self.assertEqual(licensed["pos_selected"],"NOUN")
        self.assertEqual(licensed["pos_contextual"],"VERB")
        self.assertEqual(licensed["pos_final_source"],"certified_grammar")

    def test_unknown_hypotheses_never_become_sourced_label(self):
        m=PosModel()
        result=m.analyze([token("嶲冭")],observe=True)[0]
        self.assertTrue(result["pos_unresolved"])
        self.assertEqual(result["pos_contextual"],"X")
        self.assertEqual(result["pos_candidates"],["X"])
        self.assertIn("VERB",result["pos_provisional_candidates"])
        self.assertEqual(result["pos_trace"]["decision"],"UNKNOWN_OR_WEAK_CANDIDATE")

    def test_trace_switch_preserves_outputs(self):
        m=PosModel({"正在":{"ADV":26},"听":{"VERB":10}})
        data=[token("正在","ADV","VERB"),token("听","VERB")]
        observed=m.analyze(data,mode="untuned",observe=True)
        for t in observed:
            self.assertIn("features",t.pop("pos_trace"))
        self.assertEqual(observed,m.analyze(data,mode="untuned"))

    def test_version_and_digest_detect_checkpoint_tampering(self):
        m=PosModel(counts={"报道":{"VERB":18,"NOUN":5}},weights={parameter("VERB","bias"):0.7})
        data=[token("报道","NOUN","VERB")]
        with TemporaryDirectory() as directory:
            path=Path(directory)/"checkpoint.json"
            state=m.checkpoint()
            path.write_text(json.dumps(state),encoding="utf8")
            self.assertEqual(m.analyze(data),PosModel.load(path).analyze(data))
            state["weights"][parameter("VERB","bias")]=0.
            path.write_text(json.dumps(state),encoding="utf8")
            with self.assertRaisesRegex(ValueError,"digest or version"):
                PosModel.load(path)

    def test_guarded_context_never_replaces_high_frequency_or_single_source(self):
        def prediction(candidates, frequency, confidence):
            return {"pos_candidates": candidates, "pos_frequency_train": frequency,
                    "pos_contextual": "VERB", "pos_context_confidence": confidence,
                    "pos_lexical_top1": "NOUN", "pos_lexical_confidence": .53,
                    "pos_context_scores": {"VERB": 0., "NOUN": -1.},
                    "pos_unresolved": candidates == ["X"]}

        inputs = [prediction(["X"], 0, .61), prediction(["NOUN","VERB"], 5, .85),
                  prediction(["NOUN","VERB"], 6, .97), prediction(["NOUN","VERB"], 5, .849),
                  prediction(["NOUN"], 1, .95)]
        result = guarded_context(inputs)
        self.assertEqual([r["pos_route"] for r in result],
                         ["trained_gap", "trained_rare_confident", "dictionary_grounded",
                          "dictionary_grounded", "dictionary_grounded"])
        self.assertEqual([r["pos_contextual"] for r in result],["VERB","VERB","NOUN","NOUN","NOUN"])
        self.assertTrue(result[0]["pos_unresolved"])
        self.assertEqual(result[0]["pos_candidates"],["X"])
        self.assertEqual(result[2]["pos_context_scores"],{})
        self.assertEqual(inputs[2]["pos_contextual"],"VERB")
