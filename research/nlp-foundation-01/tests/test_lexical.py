"""Lexical adapter regressions and optional official-source reconciliation. Codex, 2026-12-01."""

import hashlib
import io
import json
import os
from pathlib import Path
import pickle
import tarfile
import tempfile
import unittest
import zipfile

from adapters.lexical import (
    _data_member, _wndb_data, _wndb_index, _wndb_sense,
    audit_cow_dependency, parse_kdml, wn_lmf,
)
from nlpir import validate_semantics


class LexicalTests(unittest.TestCase):
    def test_wn_lmf_ids_and_preserved_native_fields(self):
        contents = b"""<LexicalResource xmlns:dc="https://example.net/dc">
  <Lexicon id="fixture" version="1" language="zh">
    <Requires ref="fixture-shared" version="2"/>
    <LexicalEntry id="word1" dc:origin="synthetic">
      <Lemma writtenForm="example" partOfSpeech="v"><Pronunciation>model</Pronunciation></Lemma>
      <Sense id="s1" synset="ss1" confidenceScore="0.25"/>
      <Sense id="s2" synset="ss2"/>
    </LexicalEntry>
    <Synset id="ss1" ili="i1" members="s1"><Definition language="en">definition</Definition></Synset>
    <Synset id="ss2" ili="i2" members="s2"><SynsetRelation relType="hypernym" target="ss1"/></Synset>
  </Lexicon>
</LexicalResource>"""
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "synthetic.tar.xz"
            member = tarfile.TarInfo("native/fixture.xml")
            member.size = len(contents)
            with tarfile.open(path, "w:xz") as archive:
                archive.addfile(member, io.BytesIO(contents))
            file = {"path": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                    "adapter": "wn_lmf", "lmf_member": member.name}
            source = {"source_id": "TEST", "version": "1", "language": "zh",
                      "data_license": "author-created synthetic"}
            rows = list(wn_lmf(path, source, file))
            self.assertEqual(rows, list(wn_lmf(path, source, file)))
        for row in rows:
            validate_semantics(row)
        self.assertEqual(rows[1]["knowledge"]["ref"], "fixture-shared")
        self.assertEqual(rows[2]["knowledge"]["senses"], ["s1", "s2"])
        self.assertEqual(rows[3]["source_native"]["attributes"]["confidenceScore"], "0.25")
        self.assertEqual(rows[2]["source_native"]["attributes"]["{https://example.net/dc}origin"], "synthetic")
        self.assertEqual(rows[-1]["knowledge"]["relations"], [{"relType": "hypernym", "target": "ss1"}])

    def test_wndb_retains_lexical_pointer_and_satellite_pos(self):
        row = _wndb_data("00000001 00 s 01 term 0 001 ! 00000002 a 0102 | synthetic")
        self.assertEqual(row["pos"], "s")
        self.assertEqual(row["synset_id"], "00000001-a")
        self.assertEqual(row["relations"][0]["target_word_index"], 2)
        self.assertEqual(_wndb_index("term a 1 1 ! 1 1 00000001")["synsets"], ["00000001-a"])
        self.assertEqual(_wndb_sense("term%5:00:00:head:00 00000001 1 0")["lexical_pos_code"], "5")

    def test_kdml_hierarchy_roles_and_alternatives(self):
        tree = parse_kdml('{eat|吃:patient={food|食物:domain="fruit|水果"},agent={~}};{taste|品尝}')
        self.assertEqual(len(tree), 2)
        main = tree[0][0]
        self.assertEqual(main["name"], "eat|吃")
        self.assertEqual(main["children"][0]["role"], "patient")
        literal = main["children"][0]["children"][0]
        self.assertEqual((literal["name"], literal["role"], literal["notation"]), ("fruit|水果", "domain", "quoted"))
        self.assertEqual(main["children"][1]["name"], "~")
        self.assertEqual(tree[1][0]["name"], "taste|品尝")

    def test_data_pickle_hash_and_opcode_guard(self):
        fixtures = {"valid": pickle.dumps({"label": 6}, protocol=4),
                    "non_data": pickle.dumps(Path("example"), protocol=4)}
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "fixture.zip"
            with zipfile.ZipFile(path, "w") as archive:
                for key, value in fixtures.items():
                    archive.writestr(key, value)
            with zipfile.ZipFile(path) as archive:
                digest = hashlib.sha256(fixtures["valid"]).hexdigest()
                self.assertEqual(_data_member(archive, "valid", digest), {"label": 6})
                with self.assertRaisesRegex(ValueError, "member hash mismatch"):
                    _data_member(archive, "valid", "0" * 64)
                with self.assertRaisesRegex(ValueError, "disallowed HowNet data opcode"):
                    _data_member(archive, "non_data", hashlib.sha256(fixtures["non_data"]).hexdigest())

    @unittest.skipUnless(os.environ.get("NLP_FOUNDATION_RAW"), "set NLP_FOUNDATION_RAW to locally acquired data")
    def test_real_cow_omw_graph(self):
        raw = Path(os.environ["NLP_FOUNDATION_RAW"])
        manifests = Path(__file__).resolve().parents[1] / "manifests/lexical.json"
        files = {s["source_id"]: s["files"][0] for s in json.loads(manifests.read_text(encoding="utf-8"))}
        cow, omw = files["COW-1.1"], files["OMW-EN-2.0"]
        result = audit_cow_dependency(raw / cow["path"], cow, raw / omw["path"], omw)
        self.assertEqual(result["cow"]["counts"]["Sense"], 105175)
        self.assertEqual(result["cow"]["requires"], [{"id": "omw-en", "version": "2.0"}])
        self.assertGreater(result["shared_ili"]["unique"], 40000)
        self.assertEqual(result["cow"]["unresolved"]["sense_synset"], 0)
        self.assertEqual(result["cow"]["unresolved"]["member_sense"], 0)


if __name__ == "__main__":
    unittest.main()
