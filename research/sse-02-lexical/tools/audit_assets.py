"""Codex, 2026-12-03. Inventory real local language assets without altering any source."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import file_digest
import json
from pathlib import Path
import sqlite3


RAW = {
    "cow": "COW 1.1; WordNet-style terms",
    "cedict-current": "CC-CEDICT; CC BY-SA 4.0",
    "hsk": "HearMandarin HSK 3.0; CC BY 4.0",
    "kaikki-zh": "Kaikki/Wiktextract Chinese; local CC BY-SA lineage per DATA-01",
    "unihan": "Unicode data v3; graphemes and index attributes",
    "mmh-dictionary": "Make Me a Hanzi dictionary; LGPL-3.0-or-later per warehouse",
    "mmh-strokes": "Make Me a Hanzi strokes; Arphic per warehouse",
    "gsc-standard": "DATA-01 gsc-standard; local character level list",
    "gsc": "DATA-01 gsc; local character level list",
    "shuowen": "historical grapheme source; inventory only for modern grammar",
    "cedict": "older edition of CC-CEDICT; inventory only",
    "kaikki-en": "English index; no Chinese student POS activation",
}


def sha(path):
    with path.open("rb") as stream:
        return file_digest(stream,"sha256").hexdigest()


def ro(path):
    return sqlite3.connect(path.resolve(strict=True).as_uri()+"?mode=ro&immutable=1",uri=True)


def dbmeta(path, build, license_note):
    return {"path_relative_to_build":path.relative_to(build).as_posix(),"bytes":path.stat().st_size,
            "sha256":sha(path),"rights":license_note,"raw_redistributed":False}


def audit(build):
    result={}
    primary=build/"semantic-content-02/private/release.sqlite"
    with ro(primary) as c:
        groups=list(c.execute("select source,language,kind,category,count(*) from knowledge group by source,language,kind,category"))
    result["semantic_release"]=dbmeta(primary,build,"per-record release source lineage")|{
        "groups":[dict(source=s,language=l,kind=k,category=t,records=n) for s,l,k,t,n in groups],
        "total":sum(row[-1] for row in groups)}
    contract=build/"semantic-conversion-02/private/evaluation/final-offline-paired/stage/state/source_contracts.sqlite"
    with ro(contract) as c:
        lexical=c.execute("select count(*),count(distinct form),count(distinct identity) from lexical").fetchone()
        family=c.execute("select kind,source,count(*) from contract group by kind,source").fetchall()
    result["compiled_contracts"]=dbmeta(contract,build,"inherited local origin references")|{
        "lexical_rows_forms_ids":lexical,"contract_groups":family}
    out={}
    for name,license_note in RAW.items():
        path=build/"arls-r03/materials/lex_full"/(name+".sqlite")
        if not path.exists():
            out[name]={"status":"MISSING"}
            continue
        with ro(path) as c:
            tags=c.execute("select lang,coalesce(pos,''),count(*) from entry group by lang,pos").fetchall()
            rows,forms,refs=c.execute("select count(*),count(distinct form),count(distinct ref) from entry").fetchone()
            edge=c.execute("select rel,count(*) from edge group by rel").fetchall()
            schema=c.execute("select name,sql from sqlite_master where sql is not null order by name").fetchall()
        out[name]=dbmeta(path,build,license_note)|{
            "entry_rows":rows,"form_strings":forms,"source_refs":refs,"pos_counts":tags,
            "edge_counts":edge,"schema":schema}
    result["local_raw_indices"]=out
    notices=build/"arls-r03/materials/lex_full"
    result["private_notices"]={p.name:dbmeta(p,build,"local rights-restricted inventory, no new projection")
            for p in notices.glob("*private-summary.json")}
    normalized=build/"nlp-foundation-01/normalized"
    result["normalized"]=out={}
    for source in ("COW-1.1","HOWNET-OPEN","UD-ZH-GSDSIMP"):
        file=normalized/(source+".jsonl")
        records=Counter(); splits=Counter(); fields=Counter()
        with file.open(encoding="utf8") as f:
            for line in f:
                row=json.loads(line)
                records[row["record_kind"]]+=1
                if split:=row.get("document",{}).get("split"):
                    splits[split]+=1
                if row["record_kind"] in {"lexical_entry","lexical_sense"}:
                    fields.update(row.get("knowledge",{}).keys())
        out[source]=dbmeta(file,build,"original NLP-IR source-specific lineage")|{
            "records":records,"splits":splits,"lexical_fields":fields}
    result["excluded_for_normative_training"]={
        "historical":"Kyoto/TueCL, character-only gloss and Shuowen",
        "parallel_versions":"Traditional GSD duplicates GSDSimp sentence origin",
        "dev_test":"Audit only, never train or induct valency",
        "spoken_ellipsis":"AS-SRL partial role evidence stays distinct from normative mandatory-slot permission",
        "restricted":"Unresolved raw commercial or data license kept local and not newly projected"
    }
    return result


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("--build",required=True,type=Path)
    p.add_argument("--out",required=True,type=Path)
    a=p.parse_args()
    value=audit(a.build.resolve())
    a.out.write_text(json.dumps(value,ensure_ascii=False,indent=2)+"\n",encoding="utf8",newline="\n")
    print({k:len(v) for k,v in value.items()})
