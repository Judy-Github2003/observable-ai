"""Reference boundary-input validator. Not a parser, not an evaluation oracle."""
import json

def validate(row):
    allowed={"id","text","arm","tokens","syntax_hint"}
    if set(row)-allowed: raise ValueError("unexpected/possibly gold field")
    text=row.get("text"); arm=row.get("arm")
    if not isinstance(row.get("id"),str) or not row["id"] or not isinstance(text,str) or not text or arm not in ("A","B","C","D"):
        raise ValueError("invalid input header")
    if arm=="B":
        if "tokens" in row or "syntax_hint" in row: raise ValueError("B must not receive teacher hints")
        return True
    if ("syntax_hint" in row)!=(arm=="D"): raise ValueError("syntax hint restricted to D")
    tokens=row.get("tokens")
    if not isinstance(tokens,list) or not tokens: raise ValueError("tokens required")
    covered=set(); ids=set(); prior=0
    for tok in tokens:
        if set(tok)-{"id","text","start","end","pos"}: raise ValueError("invalid token fields")
        i,j=tok["start"],tok["end"]
        if type(i)!=int or type(j)!=int or not prior<=i<j<=len(text): raise ValueError("invalid or overlapping spans")
        if text[i:j]!=tok["text"] or not tok["text"].strip() or any(c.isspace() for c in tok["text"]): raise ValueError("token/text mismatch")
        if not isinstance(tok["id"],str) or not tok["id"] or tok["id"] in ids: raise ValueError("duplicate token ID")
        if arm=="A" and "pos" in tok: raise ValueError("A must not receive POS")
        if arm=="C" and not tok.get("pos"): raise ValueError("C requires POS")
        ids.add(tok["id"]); covered.update(range(i,j)); prior=j
    if covered!={i for i,c in enumerate(text) if not c.isspace()}: raise ValueError("nonspace text not exactly covered")
    for hint in row.get("syntax_hint",[]):
        if set(hint)!={"head","dependent","relation"} or hint["dependent"] not in ids or (hint["head"] is not None and hint["head"] not in ids): raise ValueError("invalid syntax hint")
    return True

def make_a(case_id, words):
    text="".join(words); tokens=[]; start=0
    for i,word in enumerate(words):
        tokens.append({"id":f"t{i}","text":word,"start":start,"end":start+len(word)})
        start+=len(word)
    row={"id":case_id,"text":text,"arm":"A","tokens":tokens};validate(row);return row

if __name__=="__main__":
    import sys
    n=0
    with open(sys.argv[1],encoding="utf-8") as f:
        for line in f:
            if line.strip(): validate(json.loads(line));n+=1
    print(f"Validated {n} input contracts (not semantic correctness)")
