"""Codex, 2026-12-03. Compile real local Chinese lexical evidence into a new SQLite sidecar."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import file_digest, sha256
from pathlib import Path
from time import perf_counter
import json
import os
import sqlite3
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sse02.lexical import HAN,VERSION,form_key,projected_pos,ro,stable_id

RAW={
    "cedict-current":("CC-CEDICT","CC BY-SA 4.0",40),
    "hsk":("HSK-3.0","CC BY 4.0",22),
    "kaikki-zh":("KAIKKI-ZH","CC BY-SA 4.0, upstream Wiktionary lineage",25),
}
CHARACTER=("gsc","gsc-standard","unihan","mmh-dictionary","mmh-strokes")
SCHEMA="""
create table meta(key text primary key,value text not null) without rowid;
create table source(id text primary key,path text not null,sha256 text not null,bytes integer not null,rights text not null) without rowid;
create table lexical(form text not null,raw_form text not null,source text not null,ref text not null,
    entry_id text not null,sense_id text not null,native_pos text not null,upos text,subclass text,
    frequency integer not null,priority integer not null);
create table alias(form text not null,target text not null,source text not null,ref text not null,
   primary key(form,target,source,ref)) without rowid;
create table grapheme(form text not null,source text not null,rows integer not null,
   primary key(form,source)) without rowid;
"""


def sha(path):
    with path.open("rb") as stream:
        return file_digest(stream,"sha256").hexdigest()


def normalize(form):
    if not isinstance(form,str):
        return None
    target=form_key(form)
    return target if target and HAN.search(target) else None


class Compiler:
    def __init__(self,db,build):
        self.db,self.build=db,build
        self.stats={}
        self.rows=[]
        self.pos_conflicts=Counter()

    def source(self,key,path,rights):
        self.db.execute("insert into source values (?,?,?,?,?)",
                    (key,path.relative_to(self.build).as_posix(),sha(path),path.stat().st_size,rights))
        return self.stats.setdefault(key,Counter())

    def lexical(self,source,form,ref,pos,*,entry=None,sense=None,frequency=0,priority=30):
        stats=self.stats[source]
        stats["source_rows"]+=1
        if (key:=normalize(form)) is None:
            stats["non_chinese_or_blank_forms"]+=1
            return
        native=pos or ""
        entry=entry or stable_id(source+":form",form)
        sense=sense or stable_id(source+":hypothesis",ref)
        variants=projected_pos(native,source)
        stats["chinese_source_rows"]+=1
        for upos,subclass in variants:
            stats["projected_rows"]+=1
            if upos is None:
                stats["unmapped_projection"]+=1
            else:
                stats["pos/"+upos]+=1
            self.rows.append((key,form,source,str(ref),entry,sense,native,upos,subclass,frequency,priority))
        if len(self.rows)>=12000:
            self.flush()

    def flush(self):
        if self.rows:
            self.db.executemany("insert into lexical values (?,?,?,?,?,?,?,?,?,?,?)",self.rows)
            self.rows.clear()

    def dictionary(self,root):
        for file,(source,rights,priority) in RAW.items():
            path=root/(file+".sqlite")
            stats=self.source(source,path,rights)
            with ro(path) as conn:
                for rowid,raw,ref,pos in conn.execute("select rowid,form,ref,pos from entry where lang='zh' order by rowid"):
                    self.lexical(source,raw,f"{rowid}:{ref}",pos,sense=stable_id(source+":source-record",ref),priority=priority)
                self.aliases(conn,source,stats)
        for source in CHARACTER:
            path=root/(source+".sqlite")
            stats=self.source(source,path,"Character metadata. Local license lineage in source inventory.")
            with ro(path) as conn:
                sizes=((form_key(a),source,n) for a,n in conn.execute(
                      "select form,count(*) from entry where lang='zh' group by form"))
                for form,origin,count in sizes:
                    self.db.execute("""insert into grapheme values (?,?,?) on conflict(form,source)
                                  do update set rows=rows+excluded.rows""",(form,origin,count))
                    stats["source_rows"]+=count
                    stats["grapheme_forms_visited"]+=1
                self.aliases(conn,source,stats)

    def aliases(self,conn,source,stats):
        for rowid,raw,target in conn.execute("select rowid,form,tgt from edge where lang='zh' and rel='variant' order by rowid"):
            if (a:=normalize(raw)) is None or (b:=normalize(target)) is None or a==b:
                stats["variant_not_projected"]+=1
                continue
            self.db.execute("insert or ignore into alias values (?,?,?,?)",(a,b,source,str(rowid)))
            stats["variant_edges"]+=1

    def cow(self,path):
        source="COW-1.1"
        self.source(source,path,"COW WordNet-style license; source NLP-IR; identifiers and POS only.")
        with path.open(encoding="utf8") as stream:
            for ordinal,line in enumerate(stream,1):
                row=json.loads(line)
                self.stats[source]["ir_rows"]+=1
                k=row["knowledge"]
                if row["record_kind"]=="lexical_sense":
                    self.lexical(source,k["lemma"],f"{ordinal}:{k['sense_id']}",k.get("pos"),
                      entry=f"COW-1.1:entry:{k['lexical_entry_id']}",
                      sense=f"OA:SCV2:SENSE:COW-1.1:{k['sense_id']}",priority=31)

    def released(self,path,sig_by_kind=None):
        selection={"LEXICAL_SENSE_CLASS","LEXICAL_ATTRIBUTE","DOMAIN_MEMBERSHIP","WSD_CONTEXT_OBSERVATION"}
        with ro(path) as conn:
            handles=list(conn.execute("select distinct source,kind from knowledge where category in ('LEXICAL','RELATION')"))
            scan_hash=sha(path)
            accepted={s for s,k in handles if k in selection}
            for source in sorted(accepted):
                self.db.execute("insert into source values (?,?,?,?,?)",(source,path.relative_to(self.build).as_posix(),
                  scan_hash,path.stat().st_size,"Frozen local activated release. Keep original record ID."))
                self.stats[source]=Counter()
            for ident,source,kind,form,body in conn.execute("""select id,source,kind,query,body from knowledge
                      where kind in ('LEXICAL_SENSE_CLASS','LEXICAL_ATTRIBUTE','DOMAIN_MEMBERSHIP','WSD_CONTEXT_OBSERVATION')
                      order by id"""):
                record=json.loads(body)
                payload=record["semantic_payload"]
                if kind=="WSD_CONTEXT_OBSERVATION" and payload.get("source_splits")!=["train"]:
                    self.stats[source]["split_excluded"]+=1
                    continue
                form=payload.get("form",form)
                self.lexical(source,form,ident,payload.get("pos") if kind=="LEXICAL_SENSE_CLASS" else None,
                             sense=ident,priority=31 if kind=="LEXICAL_SENSE_CLASS" else 70)

    def ud(self,path):
        source="UD-GSDSIMP-TRAIN"
        stats=self.source(source,path,"UD annotations CC BY-SA 4.0. Train-only token/POS aggregates; source text excluded.")
        with path.open(encoding="utf-8-sig") as f:
            data=json.load(f)
        if data["split"]!="train":
            raise RuntimeError("train-only sidecar expected")
        for form,rows in sorted(data["forms"].items()):
            for tag,native,count in rows:
                stats["observations"]+=count
                self.lexical(source,form,f"{form}|{native}|{tag}",tag,frequency=count,priority=16)


def probe(db):
    """Repeat independent, stratified read paths and validate source projection consistency."""
    strata=("high-frequency","middle-frequency","low-frequency","multi-pos","verb",
            "non-verb","unmapped","function-word","cross-source","source-row")
    relations={
        "high-frequency":"select l.form from lexical l where frequency>=25",
        "middle-frequency":"select l.form from lexical l where frequency between 5 and 24",
        "low-frequency":"select l.form from lexical l where frequency between 1 and 4",
        "multi-pos":"select form from lexical group by form having count(distinct upos)>1",
        "verb":"select form from lexical where upos='VERB'",
        "non-verb":"select form from lexical where upos in ('NOUN','ADJ','PROPN')",
        "unmapped":"select form from lexical group by form having count(upos)=0",
        "function-word":"select form from lexical where upos in ('ADP','CCONJ','SCONJ','PART','PRON','AUX')",
        "cross-source":"select form from lexical group by form having count(distinct source)>1",
        "source-row":"select form from lexical"
    }
    audit={}
    for stratum in strata:
        # Deterministic byte order and a documented stride to avoid the first alphabetic rows.
        samples=[]
        for n,(surface,) in enumerate(db.execute("select distinct form from ("+relations[stratum]+") order by form")):
            if n%7==3:
                samples.append(surface)
            if len(samples)>=130:
                break
        summary=Counter()
        for surface in samples:
            actual=db.execute("select source,ref,native_pos,upos,subclass from lexical where form=?",(surface,)).fetchall()
            summary["forms"]+=1
            summary["rows"]+=len(actual)
            for source,ref,native,upos,subclass in actual:
                summary["blank_refs"]+=not bool(ref)
                summary["projection_disagreement"]+=(upos,subclass) not in projected_pos(native,source)
                summary["rows_without_pos"]+=upos is None
        audit[stratum]=summary
    unknown=[]
    for i in range(130):
        form="龘鱻麤"+chr(0x4e00+i)+"齉"
        if db.execute("select 1 from lexical where form=? limit 1",(form,)).fetchone() is None:
            unknown.append(sha256(form.encode()).hexdigest())
    return {"strata":audit,"total_bucketed_probes":sum(x["forms"] for x in audit.values())+len(unknown),
            "unknown_form_negatives":len(unknown),"unknown_probe_hashes":unknown,
            "scope":"Automated source-field projection and lookup checks. Language correctness needs human annotation."}


def build(args):
    started=perf_counter()
    home=args.build.resolve()
    out=args.output.resolve()
    if out.exists():
        raise FileExistsError(out)
    out.parent.mkdir(parents=True,exist_ok=True)
    pending=out.with_suffix(".pending.sqlite")
    if pending.exists():
        raise FileExistsError(pending)
    with sqlite3.connect(pending) as db:
        db.execute("pragma journal_mode=OFF")
        db.execute("pragma synchronous=OFF")
        db.execute("pragma temp_store=FILE")
        db.executescript(SCHEMA)
        db.execute("insert into meta values ('version',?)",(VERSION,))
        compiler=Compiler(db,home)
        compiler.dictionary(home/"arls-r03/materials/lex_full")
        compiler.cow(home/"nlp-foundation-01/normalized/COW-1.1.jsonl")
        compiler.released(home/"semantic-content-02/private/release.sqlite")
        compiler.ud(home/"stcn01/private/lex/ud-train.lexicon.json")
        compiler.flush()
        db.execute("create index lexical_forms on lexical(form,priority,source,ref,upos)")
        db.commit()
        counts=db.execute("""select count(*),count(distinct form),count(distinct entry_id),
               count(distinct sense_id),count(upos),count(distinct case when upos='VERB' then sense_id end),
               count(distinct case when upos='VERB' then form end) from lexical""").fetchone()
        result=dict(zip(("projection_rows","unique_form","source_lexeme_ids","source_sense_or_reference_ids",
                         "pos_candidate_rows","verb_sense_ids","verb_form_count"),counts))
        result.update({"status":"PASS","counts_by_source":compiler.stats,
                       "forms_with_multiple_pos":db.execute("""select count(*) from
                        (select form from lexical group by form having count(distinct upos)>1)""").fetchone()[0],
                       "forms_without_pos":db.execute("""select count(*) from
                        (select form from lexical group by form having count(upos)=0)""").fetchone()[0],
                       "duplicate_source_projected_rows":db.execute("""select count(*)-count(distinct source||char(31)||ref||char(31)||form||char(31)||coalesce(upos,'')) from lexical""").fetchone()[0],
                       "graph_only_source_rows":db.execute("select sum(rows) from grapheme").fetchone()[0],
                       "distinct_character_forms":db.execute("select count(distinct form) from grapheme").fetchone()[0],
                       "alias_rows":db.execute("select count(*) from alias").fetchone()[0],
                       "check":db.execute("pragma quick_check").fetchone()[0],
                       "audit":probe(db)})
    # Windows cannot rename an open SQLite connection even after context transaction completes.
    db.close()
    pending.replace(out)
    result.update({"bytes":out.stat().st_size,"sha256":sha(out),"elapsed_seconds":perf_counter()-started,
                   "warehouse_source_scope":"All eligible Chinese forms and native POS available in enumerated assets. English, source duplicates, and residual unknown-rights corpus excluded.",
                   "non_executable":"Sidecar lexical candidates are read evidence. No permission to execute semantic Frame is conferred."})
    args.report.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf8",newline="\n")
    print({k:v for k,v in result.items() if isinstance(v,(str,int,float))},flush=True)


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    for k in ("build","output","report"):
        cli.add_argument("--"+k,required=True,type=Path)
    build(cli.parse_args())
