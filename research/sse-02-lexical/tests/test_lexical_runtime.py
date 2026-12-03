"""Codex, 2026-12-03. Preserve independent POS and source-faithful lexical projection."""
from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sse02.lexical import LexicalIndex,VERSION,projected_pos
from sse02.pos import PosModel,finalize


class LexicalContracts(unittest.TestCase):
    def test_classifier_and_multitag_are_distinct(self):
        self.assertEqual(projected_pos("noun; measure word","HSK"),[("NOUN",None),("NOUN","classifier")])
        self.assertEqual(projected_pos("unrecognized","HSK"),[(None,None)])
        self.assertEqual(projected_pos("r","COW-1.1"),[("ADV",None)])
        self.assertEqual(projected_pos("r","native"),[("PRON",None)])

    def test_explicit_variant_can_offer_pos_without_erasing_exact_source_row(self):
        with TemporaryDirectory() as home:
            path=Path(home)/"index.sqlite"
            db=sqlite3.connect(path)
            db.executescript("""
                create table meta (key,value);
                create table lexical (form,raw_form,source,ref,entry_id,sense_id,native_pos,upos,subclass,frequency,priority);
                create table alias (form,target,source,ref);
                create table grapheme (form,source,rows);
            """)
            db.execute("insert into meta values ('version',?)",(VERSION,))
            db.execute("insert into alias values ('啟動','启动','synthetic','a')")
            db.execute("insert into lexical values ('啟動','啟動','unmapped','r1','e1','s1','',null,null,0,10)")
            db.execute("insert into lexical values ('启动','启动','attested','r2','e2','s2','verb','VERB',null,1,1)")
            db.commit()
            db.close()
            student=LexicalIndex(path)
            try:
                candidate=student.candidates_for("啟動")
                self.assertEqual([(r["pos"],r["alignment"]) for r in candidate],[("VERB","declared_variant")])
                self.assertEqual([row[2] for row in student.raw_lookup("啟動")["lexical_source_rows"]],["unmapped"])
            finally:
                student.close()

    def test_no_validated_graph_keeps_lexical_result(self):
        token={"surface":"购买","span":[0,2],"pos_candidates":["VERB"],"sense_candidates":[],
               "preferred_pos":"VERB","pos_selected":None}
        row=PosModel().analyze([token],mode="dictionary")[0]
        result=finalize([row],[None],validated=False)[0]
        self.assertEqual(result["pos_selected"],"VERB")
        self.assertFalse(result["pos_final_syntax_validated"])
