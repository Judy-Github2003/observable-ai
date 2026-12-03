"""Codex, 2026-12-03. Read-only Chinese lexical capability index and routing adapter."""
from collections import Counter, OrderedDict, defaultdict
from contextlib import closing
from hashlib import sha256
from pathlib import Path
import re
import sqlite3
import unicodedata

VERSION="sse02.lexical.v1"
POS=frozenset("ADJ ADP ADV AUX CCONJ DET INTJ NOUN NUM PART PRON PROPN PUNCT SCONJ SYM VERB X".split())
MAP={
    "n":"NOUN","noun":"NOUN","名词":"NOUN","v":"VERB","verb":"VERB","动词":"VERB",
    "a":"ADJ","s":"ADJ","adj":"ADJ","adjective":"ADJ","形容词":"ADJ",
    "r":"ADV","adv":"ADV","adverb":"ADV","副词":"ADV",
    "name":"PROPN","proper noun":"PROPN","proper_noun":"PROPN","pn":"PROPN","专名":"PROPN",
    "pron":"PRON","pronoun":"PRON","代词":"PRON","prep":"ADP","p":"ADP","preposition":"ADP",
    "postp":"ADP","介词":"ADP","det":"DET","determiner":"DET","限定词":"DET",
    "num":"NUM","numeral":"NUM","数词":"NUM","intj":"INTJ","interjection":"INTJ","叹词":"INTJ",
    "particle":"PART","prt":"PART","助词":"PART","aux":"AUX","auxiliary":"AUX","助动词":"AUX",
    "symbol":"SYM","punct":"PUNCT","polite":"INTJ","aspect particle":"PART",
    "m":"NUM","d":"ADV"}
CLASSIFIERS=frozenset({"cl","classifier","measure word","quantifier word","量词"})
CONJUNCTIONS=frozenset({"conj","conjunction","c","连词"})
HAN=re.compile(r"[\u3400-\u9fff\U00020000-\U0003134f]")
SPLIT=re.compile(r"[;；|]+")


def form_key(form):
    return unicodedata.normalize("NFKC",form).strip()


def projected_pos(raw,source=""):
    """Projection preserves tags and lexical ambiguity in its owning entry."""
    if not raw:
        return [(None,None)]
    pairs=[]
    for piece in SPLIT.split(raw):
        token=piece.strip()
        if not token:
            continue
        lower=token.lower()
        if token in POS:
            pairs.append((token,None))
        elif lower in CLASSIFIERS:
            pairs.append(("NOUN","classifier"))
        elif lower in CONJUNCTIONS:
            pairs.extend((("CCONJ","connector_hypothesis"),("SCONJ","connector_hypothesis")))
        elif lower=="r" and not source.startswith("COW"):
            pairs.append(("PRON",None))
        else:
            pairs.append((MAP.get(lower),None))
    return list(dict.fromkeys(pairs)) or [(None,None)]


def stable_id(namespace,*parts):
    return namespace+":"+sha256("\x1f".join(str(p) for p in parts).encode()).hexdigest()[:24]


def ro(path):
    return sqlite3.connect(Path(path).resolve(strict=True).as_uri()+"?mode=ro&immutable=1",uri=True)


class LexicalIndex:
    def __init__(self,path, *, cache_size=24000, candidates=40):
        self.db=ro(path)
        version=self.db.execute("select value from meta where key='version'").fetchone()
        if not version or version[0]!=VERSION:
            self.db.close()
            raise ValueError("lexical sidecar version mismatch")
        self.cache_size,self.candidates=cache_size,candidates
        self.cache=OrderedDict()
        self.counters=Counter()

    def close(self):
        self.db.close()

    def prefetch(self,forms):
        keys=sorted({form_key(s) for s in forms if s and form_key(s) not in self.cache})
        if not keys:
            return
        for start in range(0,len(keys),450):
            batch=keys[start:start+450]
            slots=",".join("?" for _ in batch)
            self.counters["form_batches"]+=1
            obtained=defaultdict(list)
            for row in self.db.execute(f"""select form,raw_form,source,ref,entry_id,sense_id,
                  native_pos,upos,subclass,frequency,priority from lexical
                  where form in ({slots}) order by form,priority,source,ref,upos""",batch):
                obtained[row[0]].append(row)
            for key in batch:
                rows=obtained.get(key,())
                self.counters["source_rows_read"]+=len(rows)
                self.cache[key]=(tuple(rows),False)
                self.cache.move_to_end(key)
                while len(self.cache)>self.cache_size:
                    self.cache.popitem(last=False)
            self.counters["queried_forms"]+=len(batch)

    def candidates_for(self,form):
        key=form_key(form)
        if key not in self.cache:
            self.prefetch([key])
        values,alias_seen=self.cache.get(key,((),False))
        if not alias_seen and not any(row[7] is not None for row in values):
            # Alias links are explicit and stay distinguishable from exact matches.
            aliases=list(self.db.execute("select target,source,ref from alias where form=? order by source,target,ref limit 16",(key,)))
            if aliases:
                targets=sorted({row[0] for row in aliases})
                self.prefetch(targets)
                values=(*values,*(row for target in targets for row in self.cache.get(target,((),False))[0]
                                      if row[0]==target))
                self.counters["alias_reads"]+=len(aliases)
            self.cache[key]=(values,True)
        available=[r for r in values if r[7] is not None]
        representatives={}
        for row in available:
            representatives.setdefault(row[7],row)
        ordered=[*representatives.values(),*(r for r in available if r!=representatives[r[7]])]
        self.counters["pos_rows_used"]+=min(len(ordered),self.candidates)
        self.counters["pos_rows_trimmed"]+=max(0,len(ordered)-self.candidates)
        self.counters["known_form_without_pos"]+=bool(values and not ordered)
        return [{
            "source":src,"lexeme_id":entry,"sense_id":sid,"native_pos":native,
            "pos":upos,"grammatical_subclass":subclass,"frequency":freq,
            "semantic_type":"classifier" if subclass=="classifier" else None,"type":None,
            "confidence":"source_pos" if norm==key else "variant_pos",
            "evidence":[f"sse02:lexical:{src}:{ref}"],"normalized_form":norm,
            "source_form":raw,"alignment":"exact" if norm==key else "declared_variant",
            "source_row_count":len(values)
        } for norm,raw,src,ref,entry,sid,native,upos,subclass,freq,_ in ordered[:self.candidates]]

    def raw_lookup(self,form):
        """All source rows, including unmapped/graph-only records, on explicit audit request."""
        key=form_key(form)
        values=self.db.execute("""select form,raw_form,source,ref,entry_id,sense_id,native_pos,upos,
                                   subclass,frequency,priority from lexical where form=?
                                   order by priority,source,ref,upos""",(key,)).fetchall()
        return {"lexical_source_rows":values,
                "grapheme_sources":self.db.execute(
                    "select source,rows from grapheme where form=? order by source",(key,)).fetchall(),
                "aliases":self.db.execute("select target,source,ref from alias where form=? order by source,target,ref",(key,)).fetchall()}


class LayeredLexicon:
    """Keep SSE-01 segmentation independent of newly projected POS assets."""
    def __init__(self,legacy,index=None):
        self.legacy,self.index=legacy,index

    def prefetch(self,forms):
        self.legacy.prefetch(forms)

    def lookup(self,surface):
        return self.legacy.lookup(surface)

    def annotated(self,item,senses,forced_pos=False):
        return self.legacy.annotated(item,senses,forced_pos)

    def annotate(self,items,forced_pos=False, *, enrich=True):
        base=self.legacy.annotate(items,forced_pos=forced_pos)
        return self.enrich(base) if enrich and not forced_pos else base

    def enrich(self,items, *, morphology=True):
        if self.index is None:
            return items
        from .morphology import nominate,splits
        self.index.prefetch([it["text"] for it in items])
        direct=[self.index.candidates_for(it["text"]) for it in items]
        fragments={fragment for it,new in zip(items,direct,strict=True)
                   if morphology and not new and not any(s["pos"]!="X" for s in it["senses"])
                   for pair in splits(it["text"]) for fragment in pair}
        self.index.prefetch(fragments)
        result=[]
        for item,new in zip(items,direct,strict=True):
            earlier=list(item["senses"])
            if morphology and not new and not any(s["pos"]!="X" for s in earlier):
                new=nominate(item["text"],self.index)
                self.index.counters["productive_nominal_forms"]+=bool(new)
            if not new:
                result.append(item)
                continue
            rows={}
            for sense in earlier+new:
                rows.setdefault((sense["sense_id"],sense["pos"]),sense)
            prior=earlier[0]
            best=prior["pos"] if prior["pos"]!="X" else new[0]["pos"]
            result.append(item|{"senses":list(rows.values()),"best_pos":best,
                                "new_evidence_hits":len(new)})
        return result
