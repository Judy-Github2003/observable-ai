"""Predicate adapter contract checks using original synthetic data. Codex, 2026-12-01."""

import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from adapters import predicate
from nlpir import json_bytes, validate_semantics


class PredicateAdapterTest(unittest.TestCase):
    def rows(self, adapter, name, text, **metadata):
        with TemporaryDirectory() as directory:
            path = Path(directory) / name
            data = text.encode("utf-8")
            path.write_bytes(data)
            file = {"path": name, "sha256": hashlib.sha256(data).hexdigest(), "adapter": adapter}
            source = {"source_id": "SYNTHETIC", "language": "en", "version": "fixture",
                      "data_license": "project-authored-fixture", "metadata": metadata}
            read = getattr(predicate, adapter)
            rows = list(read(path, source, file))
            self.assertEqual([json_bytes(item) for item in rows],
                             [json_bytes(item) for item in read(path, source, file)])
            for item in rows:
                validate_semantics(item)
                self.assertEqual(item["provenance"]["source_records"][0]["source_file_sha256"],
                                 file["sha256"])
                self.assertFalse(item["goal_candidates"])
            return rows

    def test_frame_role_uri_links_and_exact_repeated_unicode_text(self):
        rows = self.rows("propbank_frames", "fixture.xml", """
            <frameset><predicate lemma="给">
              <roleset id="给.01" name="synthetic transfer">
                <roles><role n="0" f="PAG" descr="giver"><rolelinks>
                  <rolelink resource="VerbNet" version="3.4" class="demo-1">agent</rolelink>
                </rolelinks></role></roles>
                <example><text>我 😀 我 给 书 。</text><propbank>
                  <rel relloc="3">给</rel>
                  <arg type="ARG0" start="2" end="2">我</arg>
                </propbank></example>
              </roleset>
            </predicate></frameset>""")
        lexicon, example = rows
        role = lexicon["knowledge"]["roles"][0]
        self.assertEqual(role["source_role_id"], "给.01:ARG0")
        self.assertEqual(role["links"][0]["class"], "demo-1")
        self.assertEqual(example["mentions"][0]["span"]["start"], 6)
        self.assertEqual(example["arguments"][0]["span"]["start"], 4)
        self.assertEqual(example["document"]["text"], "我 😀 我 给 书 。")

    def test_frames_without_verified_offsets_still_keep_native_fields(self):
        _, example = self.rows("propbank_frames", "x.xml", """
            <frameset><predicate lemma="hand">
              <roleset id="hand.01"><example><text>hand it over .</text><propbank>
              <rel relloc="0 2">hand over</rel>
              <arg type="ARG1" start="2" end="2">it</arg>
              </propbank></example></roleset></predicate></frameset>""")
        self.assertEqual(len(example["diagnostics"]), 2)
        self.assertIsNone(example["mentions"][0]["span"])
        self.assertIsNone(example["arguments"][0]["span"])
        self.assertEqual(example["source_native"]["children"][1]["children"][0]["attributes"]["relloc"], "0 2")

    def test_nested_verbnet_roles_stay_local_with_parent_reference(self):
        parent, child = self.rows("verbnet_xml", "event.xml", """
            <VNCLASS ID="top-1"><THEMROLES><THEMROLE type="Agent">
              <SELRESTRS logic="or"><SELRESTR Value="+" type="animate"/></SELRESTRS>
              </THEMROLE></THEMROLES><FRAMES><FRAME><DESCRIPTION primary="NP V"/>
              <SYNTAX><NP value="Agent"/><VERB/></SYNTAX><SEMANTICS><PRED value="cause">
                <ARGS><ARG type="Event" value="e1"/><ARG type="ThemRole" value="Agent"/></ARGS>
              </PRED></SEMANTICS></FRAME></FRAMES><SUBCLASSES>
              <SUBCLASS/><VNSUBCLASS ID="top-1-1"/></SUBCLASSES></VNCLASS>""")
        self.assertEqual(child["knowledge"]["parent_class_id"], parent["knowledge"]["class_id"])
        self.assertEqual(child["knowledge"]["roles"], [])
        self.assertEqual(parent["knowledge"]["roles"][0]["selectional_restrictions"][0]["attributes"]["logic"], "or")
        self.assertEqual(parent["knowledge"]["syntactic_frames"][0]["event_predicates"][0]["attributes"]["value"], "cause")
        self.assertEqual(parent["source_native"]["subclass_container"]["children"][0]["tag"], "SUBCLASS")

    def test_standoff_constituent_pointers_are_not_character_spans(self):
        first, malformed = self.rows("propbank_pointers", "sample.prop",
                                     "x.tree 2 9 gold lend lend.01 ----- 1:2*8:0-ARG0 9:0-rel 3:2-ARGM-MNR\nshort")
        self.assertIsNone(first["document"]["text"])
        self.assertEqual(first["arguments"][0]["source_tree_pointer"], "1:2*8:0")
        self.assertEqual(first["arguments"][1]["role"]["label"], "ARGM-MNR")
        self.assertIsNone(first["arguments"][0]["span"])
        self.assertIsNone(first["mentions"][0]["surface"])
        self.assertEqual(malformed["status"], "ERROR")
        self.assertEqual(malformed["source_native"]["line"], "short")

    def test_skeleton_placeholder_and_two_predicate_columns(self):
        item, = self.rows("propbank_skeleton", "sample.gold_skel", """
            x 0 0 [WORD] NNP (S(NP*) - - (ARG0*) (ARG0*)
            x 0 1 [WORD] VB (VP* act act.01 (V*) *
            x 0 2 [WORD] VB (VP* see see.01 * (V*)
            x 0 3 [WORD] NN (NP*))) - - (ARG1*) (ARG1*)
        """)
        self.assertEqual([p["selected_predicate_sense_id"] for p in item["predicates"]], ["act.01", "see.01"])
        self.assertEqual(len(item["arguments"]), 4)
        self.assertEqual(item["source_native"]["rows"][1][3], "[WORD]")
        self.assertEqual(item["arguments"][2]["source_start"], 0)

    def test_chinese_frames_and_standoff_dialect(self):
        sample, = self.rows("cpb_frames", "sample.xml", """
            <verb><id>借</id><frameset id="f1">
            <role argnum="0" argrole="source-role"/><frame><mapping><V/></mapping></frame>
            </frameset></verb>""", preview_only=True)
        self.assertTrue(sample["knowledge"]["preview_only"])
        self.assertEqual(sample["knowledge"]["roles"][0]["source_role_id"], "借:f1:ARG0")
        roles, = self.rows("cpb_pointers", "sample.prop", "chtb.fid 0 1 gold 借.01 ----- 0:1-ARG0 1:0-rel")
        self.assertEqual(roles["mentions"][0]["lemma"], "借")
        self.assertEqual(roles["arguments"][0]["role"]["scheme"], "CPB:fixture")


if __name__ == "__main__":
    unittest.main()
