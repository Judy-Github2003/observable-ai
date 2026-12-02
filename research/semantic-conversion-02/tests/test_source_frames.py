"""Codex, 2026-12-02. Tests for the source frame proposal and its provenance gate."""
from unittest import TestCase

from scvc02.source_frames import FRAME_FORMS, NAMESPACE, infer_frames


class StubSource:
    def __init__(self, entries):
        self.entries = entries

    def contracts(self, kind, key):
        if kind == "valency":
            return self.entries.get(key, ())
        return ()


def witness(labels, *, namespace=NAMESPACE, source="AS-SRL"):
    return {"source": source, "pattern": {"namespace": namespace, "native_attested_roles": labels},
            "observation_count": 1, "evidence": ("native:validated:train",)}


class SourceFramesTests(TestCase):
    def test_source_attestation_proposes_a_typed_nondestructive_frame(self):
        source = StubSource({"带给": (witness(("ARG0", "ARG1", "ARG2")),)})
        frame, = infer_frames(source, "带给")
        self.assertEqual(frame.key, "bring-to")
        self.assertEqual(tuple(role.name for role in frame.roles), ("agent", "theme", "recipient"))
        self.assertEqual(frame.evidence[1:], ("native:validated:train",))
        self.assertIsNone(frame.effect)

    def test_same_role_labels_do_not_cross_source_or_namespace(self):
        source = StubSource({"带给": (witness(("ARG0", "ARG1", "ARG2"), source="DocFEE"),
                                      witness(("ARG0", "ARG1", "ARG2"), namespace="foreign"),
                                      witness(("ARG0", "ARG1")),
                                      witness(("ARG2",)))})
        self.assertEqual(infer_frames(source, "带给"), ())

    def test_native_arg_zero_is_not_universally_agent(self):
        source = StubSource({"出现": (witness(("ARG0", "ARG1")),),
                             "担心": (witness(("ARG0", "ARG1")),)})
        first, = infer_frames(source, "出现")
        second, = infer_frames(source, "担心")
        self.assertEqual(first.roles[0].name, "location")
        self.assertEqual(second.roles[0].name, "experiencer")

    def test_unknown_cue_and_shutoff(self):
        self.assertNotIn("未知谓词", FRAME_FORMS)
        self.assertEqual(infer_frames(StubSource({}), "未知谓词"), ())
        self.assertEqual(infer_frames(None, "出现"), ())
