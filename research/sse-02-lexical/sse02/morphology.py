"""Codex, 2026-12-03. Productive Chinese right-headed noun candidates from real component evidence."""
from .lexical import HAN,stable_id

VERSION="sse02.nominal-formation.v1"
AGENT_SUFFIX=frozenset({"员","工","者","师","手"})
NEGATING_PREFIX=frozenset("不未无非没")
MODIFIER_POS=frozenset({"NOUN","VERB","ADJ","PROPN"})


def splits(surface):
    """Bound the constructor to Chinese word-level unknowns."""
    if not 2<=len(surface)<=8 or surface[0] in NEGATING_PREFIX or not all(HAN.fullmatch(ch) for ch in surface):
        return ()
    return tuple((surface[:i],surface[i:]) for i in range(1,len(surface)))


def nominate(surface,lexicon):
    candidates=[]
    for left,right in splits(surface):
        left_rows=[r for r in lexicon.candidates_for(left) if r["pos"] in MODIFIER_POS
                   and r["alignment"]=="exact" and r.get("grammatical_subclass")!="classifier"]
        right_rows=[r for r in lexicon.candidates_for(right)
                    if r["pos"]=="NOUN" and r["alignment"]=="exact"
                    and r.get("grammatical_subclass")!="classifier"]
        if not left_rows or not right_rows:
            continue
        head=right_rows[0]
        modifier=left_rows[0]
        agent=right in AGENT_SUFFIX and any(r["pos"] in {"VERB","NOUN"} for r in left_rows)
        if not agent and len(left)==1 and len(right)==1:
            # Two unrelated single-character hypotheses are too permissive
            # unless both nominal components have independent source support.
            if (len({r["source"] for r in left_rows if r["pos"] in {"NOUN","ADJ"}})<2
                    or len({r["source"] for r in right_rows})<2):
                continue
        semantic_type="person" if agent else None
        candidates.append((agent,len(left),{
            "source":"SSE02-COMPOSITION","sense_id":stable_id(VERSION,surface,left,right),
            "lexeme_id":stable_id("sse02:provisional-form",surface),
            "confidence":"compositional_candidate","native_pos":"productive_nominal",
            "pos":"NOUN","frequency":0,"type":semantic_type,"semantic_type":semantic_type,
            "grammatical_subclass":None,"alignment":"composed",
            "evidence":[VERSION,modifier["sense_id"],head["sense_id"]],
            "construction":{"modifier":left,"head":right,"split_index":len(left),
                            "role":"agentive" if agent else "right-headed compound",
                            "guard":"explicit lexical evidence for both components"},
        }))
    candidates.sort(key=lambda item:(not item[0],-item[1],item[2]["sense_id"]))
    return [row for _,_,row in candidates[:3]]
