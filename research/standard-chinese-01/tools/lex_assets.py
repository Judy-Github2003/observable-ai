"""Codex, 2026-12-03. Compile a train-only UD POS view and check the frozen native splits."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import file_digest, sha256
from pathlib import Path
from statistics import median
from time import perf_counter
import json
import sqlite3
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from stcn.lexical import Lexicon, UPOS, VERSION
from stcn.segment import segment


UD_SOURCE = "nlp-foundation-01/syntax-refetch/ud-gsdsimp-r2.17"
OVERLAY = "semantic-conversion-02/private/evaluation/final-offline-paired/stage/state/source_contracts.sqlite"
PARENT = "semantic-content-02/private/release.sqlite"


def filehash(path):
    with path.open("rb") as fp:
        return file_digest(fp,"sha256").hexdigest()


def save(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+"\n",encoding="utf8")


def write_jsonl(path,rows):
    with path.open("w",encoding="utf8",newline="\n") as fp:
        for row in rows:
            fp.write(json.dumps(row,ensure_ascii=False)+"\n")


def parse(path):
    rows = path.read_text(encoding="utf8").strip().split("\n\n")
    for row in rows:
        raw_id = text = None
        tokens = []
        for line in row.splitlines():
            if line.startswith("# sent_id = "):
                raw_id = line.removeprefix("# sent_id = ")
            if line.startswith("# text = "):
                text = line.removeprefix("# text = ")
            if line.startswith("#"):
                continue
            fields = line.split("\t")
            if fields[0].isdigit():
                tid,form,lemma,pos,xpos,feats,head,rel,deps,misc = fields
                tokens.append((int(tid),form,pos,xpos,int(head),rel))
        if not tokens or not text or raw_id is None:
            raise ValueError("Malformed official CoNLL-U block")
        yield raw_id,text,tokens


def align(text,tokens):
    cursor = 0
    data = []
    for tid,form,pos,xpos,head,rel in tokens:
        while cursor<len(text) and text[cursor].isspace():
            cursor += 1
        if not text.startswith(form,cursor) or any(ch.isspace() for ch in form):
            return None
        data.append({"id":"t"+str(tid),"text":form,"start":cursor,"end":cursor+len(form),
                     "pos":pos,"xpos":xpos,"head":None if head==0 else "t"+str(head),"relation":rel})
        cursor += len(form)
    return data if not text[cursor:].strip() else None


def build_ud(build,out):
    root = build/UD_SOURCE
    frequencies = defaultdict(Counter)
    inventory = {}
    for split in ("train","dev","test"):
        path = root/f"zh_gsdsimp-ud-{split}.conllu"
        tag_tokens, native_xpos = Counter(), Counter()
        distinct = set()
        prompt,a,refs = [],[],[]
        received = errors = 0
        for raw_id,text,tokens in parse(path):
            received += 1
            for _,form,pos,xpos,_,_ in tokens:
                if pos not in UPOS:
                    raise ValueError("nonstandard UPOS label")
                tag_tokens[pos] += 1
                native_xpos[xpos] += 1
                distinct.add((form,pos,xpos))
                if split=="train":
                    frequencies[form][pos,xpos] += 1
            aligned = align(text,tokens)
            if aligned is None:
                errors += 1
                continue
            cid = "ud-"+split+"-"+sha256(raw_id.encode("utf8")).hexdigest()[:18]
            prompt.append({"id":cid,"text":text,"arm":"B"})
            a.append({"id":cid,"text":text,"arm":"A","tokens":[
                {k:v for k,v in tok.items() if k in {"id","text","start","end"}} for tok in aligned]})
            refs.append({"id":cid,"tokens":aligned})
        write_jsonl(out/f"ud-{split}.B.jsonl",prompt)
        write_jsonl(out/f"ud-{split}.A.jsonl",a)
        write_jsonl(out/f"ud-{split}.references.jsonl",refs)
        inventory[split] = {"raw_sha256":filehash(path),"sentences":received,
                            "raw_span_comparable":len(prompt),"alignment_failures":errors,
                            "upos_tokens":dict(tag_tokens),"xpos_tokens":dict(native_xpos),
                            "observed_form_upos_xpos":len(distinct),
                            "references_sha256":filehash(out/f"ud-{split}.references.jsonl")}
    count = {
        form:[[pos,xpos,n] for (pos,xpos),n in sorted(rows.items())]
        for form,rows in sorted(frequencies.items())
    }
    inherited = {"schema":"stcn.ud-lex.v1","split":"train","sha256":inventory["train"]["raw_sha256"],
                 "forms":count}
    save(out/"ud-train.lexicon.json",inherited)
    inventory["license_sha256"] = filehash(root/"LICENSE.txt")
    inventory["license"] = "CC BY-SA 4.0"
    inventory["version"] = "UD Chinese GSDSimp r2.17"
    inventory["index_forms"] = len(count)
    inventory["index_sha256"] = filehash(out/"ud-train.lexicon.json")
    save(out/"UD_POS_INVENTORY.json",inventory)
    return count, inventory


def raw_counts(path,table,group,where=""):
    db = sqlite3.connect(path.resolve(strict=True).as_uri()+"?mode=ro&immutable=1",uri=True)
    try:
        db.execute("PRAGMA query_only=1")
        return db.execute(f"SELECT {group},count(*) FROM {table} {where} GROUP BY {group}").fetchall()
    finally:
        db.close()


def live_base(build):
    # Import the owning frozen read-only asset adapters without modifying archives.
    reference = build/"semantic-learning-02/ref-fda"
    sys.path.insert(0,str(reference/"fda-task"))
    from adapters.live import frozen_imports,load_engine
    frozen = reference/"frozen"
    frozen_imports(frozen/"research")
    engine = load_engine(frozen/"research",checkpoint=frozen/"checkpoint.json",
                         source=build/PARENT,overlay=build/OVERLAY,knowledge=True)
    return engine


def review_sample(lexicon, count, out):
    """Deterministic stratified cross-source comparison, separate from manual adjudication."""
    strata = defaultdict(list)
    for form,rows in count.items():
        for pos,xpos,n in rows:
            band = 0 if n==1 else 1 if n<5 else 2 if n<20 else 3
            strata[pos,band].append((form,pos,xpos,n))
    for rows in strata.values():
        rows.sort(key=lambda row:sha256("\x1f".join(map(str,row)).encode("utf8")).digest())
    selected = []
    cursor = 0
    while len(selected)<1000:
        start = len(selected)
        for _,rows in sorted(strata.items()):
            if cursor<len(rows) and len(selected)<1000:
                selected.append(rows[cursor])
        if len(selected)==start:
            break
        cursor += 1
    lexicon.prefetch(row[0] for row in selected)
    receipts, counts = [], Counter()
    for form,pos,xpos,n in selected:
        # The indexed train POS itself is deliberately excluded from corroboration.
        candidates = [sense for sense in lexicon.lookup(form)
                      if sense["source"] in {"STCN01-REVIEWED","E3-FROZEN","COW-1.1","HOWNET-OPEN"}]
        tags = {sense["pos"] for sense in candidates}
        status = "OTHER_SOURCE_SUPPORT" if pos in tags else "OTHER_SOURCE_POS_DIFFERS" if tags else "NO_OTHER_SOURCE"
        counts[status] += 1
        receipts.append({"surface":form,"native_upos":pos,"native_xpos":xpos,"token_count":n,
                         "other_pos":sorted(tags),"disposition":status,
                         "evidence_ids":[sense["sense_id"] for sense in candidates]})
    write_jsonl(out/"lexical-stratified-audit.private.jsonl",receipts)
    return {"method":"machine cross-source comparison", "frequencies":dict(counts),
            "audited_form_upos_xpos":len(selected),"strata":len(strata),
            "manual_or_independently_adjudicated":0,
            "receipt_sha256":filehash(out/"lexical-stratified-audit.private.jsonl")}


def _sets(tokens):
    return {(row["start"],row["end"]) for row in tokens}


def _metrics(c):
    positive, predicted, hit = c["gold_tokens"],c["pred_tokens"],c["span_hits"]
    p,r = hit/max(predicted,1),hit/max(positive,1)
    return {"token_precision":p,"token_recall":r,"token_f1":2*p*r/(p+r) if p+r else 0.,
            "sentence_exact":c["sentence_exact"]/max(c["sentences"],1),"top_k_exact":c["top_k_exact"]/max(c["sentences"],1),
            "A_pos_top1":c["pos_top1"]/max(positive,1), "A_pos_recall":c["pos_recall"]/max(positive,1),
            "train_OOV_span_recall":c["oov_span_hits"]/max(c["train_oov_tokens"],1),
            "A_known_content_source_coverage":c["known_content_with_source"]/max(c["content_tokens"],1)}


def evaluate(lexicon,count,out,weights=None):
    outputs = {}
    content = {"NOUN","PROPN","VERB","ADJ","ADV","NUM"}
    for split in ("dev","test"):
        def lines(file):
            return [json.loads(line) for line in file.read_text(encoding="utf8").splitlines()]
        refs = {row["id"]:row["tokens"] for row in lines(out/f"ud-{split}.references.jsonl")}
        c = Counter()
        timing, detail = [],[]
        for prompt in lines(out/f"ud-{split}.B.jsonl"):
            expected = refs[prompt["id"]]
            original = [{k:v for k,v in tok.items() if k in {"id","text","start","end"}} for tok in expected]
            a_tokens = lexicon.annotate(original)
            began = perf_counter()
            paths = segment(prompt["text"],lexicon,weights=weights,k=4)
            timing.append(1000*(perf_counter()-began))
            gold = _sets(expected)
            produced = _sets(paths[0]["tokens"])
            oov = {(row["start"],row["end"]) for row in expected if row["text"] not in count}
            metrics = {"gold_tokens":len(gold),"pred_tokens":len(produced),"span_hits":len(gold&produced),
                       "sentence_exact":gold==produced,"top_k_exact":any(gold==_sets(item["tokens"]) for item in paths),
                       "train_oov_tokens":len(oov),"oov_span_hits":len(oov&produced),
                       "pos_top1":sum(x["pos"]==y["best_pos"] for x,y in zip(expected,a_tokens)),
                       "pos_recall":sum(any(z["pos"]==x["pos"] for z in y["senses"])
                                         for x,y in zip(expected,a_tokens)),
                       "content_tokens":sum(x["pos"] in content for x in expected),
                       "known_content_with_source":sum(x["pos"] in content and any(
                           z["source"] not in {"STCN01-UNKNOWN","STCN01-SHAPE"} for z in y["senses"])
                           for x,y in zip(expected,a_tokens)),
                       "candidate_edges":paths[0]["trace"]["edge_count"],
                       "paths_expanded":paths[0]["trace"]["expanded"],"pruned":paths[0]["trace"]["pruned"]}
            c.update(metrics)
            c["sentences"] += 1
            detail.append({"id":prompt["id"],"gold":sorted(gold),"produced":sorted(produced),"metrics":metrics})
        write_jsonl(out/f"ud-{split}.segmentation.private.jsonl",detail)
        outputs[split] = {"denominators":dict(c),"scores":_metrics(c),"median_ms":median(timing),
                          "private_detail_sha256":filehash(out/f"ud-{split}.segmentation.private.jsonl")}
    return outputs


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--build",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--lex-eval",action="store_true")
    args = p.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    count, inventory = build_ud(args.build,args.out)
    if not args.lex_eval:
        print(json.dumps({"UD_index":inventory["index_forms"],"output":str(args.out)},ensure_ascii=False))
        return
    engine = live_base(args.build)
    try:
        with Lexicon(engine=engine,ud_index=args.out/"ud-train.lexicon.json") as lexicon:
            audit = review_sample(lexicon,count,args.out)
            scores = evaluate(lexicon,count,args.out)
            e3 = {"forms":len(engine.lexicon),"senses":sum(map(len,engine.lexicon.values())),
                  "categories":dict(Counter(entry.category for senses in engine.lexicon.values() for entry in senses)),
                  "frame_forms":len(engine.frames),"frames":len(engine.frames_by_key)}
            lexical_stats = lexicon.statistics
    finally:
        if engine.sources:
            engine.sources.close()
    data = {"version":VERSION,"UD":inventory,"E3_local":e3,"cross_source_stratified":audit,
            "frozen_COW_rows_by_category":dict(raw_counts(args.build/OVERLAY,"lexical","category")),
            "frozen_SC02_lexical_rows_by_source":dict(raw_counts(args.build/PARENT,"knowledge","source",
                                                                  "WHERE kind='LEXICAL_SENSE_CLASS'")),
            "queries":lexical_stats,"segmentation":scores}
    save(args.out/"LEX_AUDIT_AND_SPLIT_EVAL.json",data)
    print(json.dumps({"cross_source":audit,"E3_local":e3,"scores":scores},ensure_ascii=False))


if __name__ == "__main__":
    main()
