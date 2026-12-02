"""Codex, 2026-12-03. Bounded deterministic lexical lattice and k-best path search."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from math import log1p
import re
import unicodedata


VERSION = "stcn.segment.v1"
DEFAULT_WEIGHTS = {
    "edge:token": -.53, "edge:unknown": -3.6, "edge:unknown-extra": -.2, "edge:shape": -1.45,
    "edge:grounded": .13, "edge:typed": .04, "edge:long": .08, "edge:ud-log-count": .015,
    "pair:NUM>NOUN": .09, "pair:DET>NOUN": .09, "pair:PROPN>VERB": .08,
}
_LATIN = re.compile(r"[A-Za-z0-9_@+\-]+")
_DECIMAL = re.compile(r"[0-9０-９]+[.．][0-9０-９]+")


def _punctuation(ch):
    return unicodedata.category(ch).startswith("P")


def score(features, weights=None):
    selected = DEFAULT_WEIGHTS if not weights else DEFAULT_WEIGHTS | weights
    return sum(selected.get(name,0.) * value for name,value in features.items())


@dataclass(frozen=True,slots=True)
class Edge:
    start: int
    end: int
    text: str
    senses: tuple
    features: dict
    pos: str


@dataclass(slots=True)
class _Path:
    edges: tuple
    features: Counter
    score: float


def _shape(text, senses):
    grounded = any(sense["source"] != "STCN01-SHAPE" for sense in senses)
    features = {"edge:token":1}
    if not senses:
        return features | {"edge:unknown":1, "edge:unknown-extra":max(0,len(text)-1)}, "X"
    pos = senses[0]["pos"]
    features.update({"pos:"+pos:1, "edge:long":len(text)>1,
                    "edge:shape":not grounded, "edge:grounded":grounded,
                    "edge:typed":grounded and any(sense["semantic_type"] is not None for sense in senses)})
    for origin in {sense["source"] for sense in senses}:
        features["source:"+origin] = 1
    attested = max((sense["frequency"] for sense in senses),default=0)
    if attested:
        features["edge:ud-log-count"] = log1p(attested)
    return {feature:value for feature,value in features.items() if value}, pos


def _candidate_spans(text, width):
    rows = []
    for start,ch in enumerate(text):
        if ch.isspace():
            continue
        if _punctuation(ch):
            rows.append((start,start+1,True))
            continue
        hi = start
        while hi < min(start+width,len(text)) and not text[hi].isspace() and not _punctuation(text[hi]):
            hi += 1
            rows.append((start,hi,hi==start+1))
        latin = _LATIN.match(text,start,start+64)
        if latin is not None and latin.end()>start+1:
            rows.append((start,latin.end(),True))
        # A punctuation glyph between decimal digits is also a numeric token
        # hypothesis. Standalone punctuation remains its own lattice arc.
        decimal = _DECIMAL.match(text,start,start+64)
        if decimal is not None:
            rows.append((start,decimal.end(),False))
    # Duplicate coordinates may be both grounded and allowed unknown-script fallback.
    unique = {}
    for start,end,required in rows:
        unique[start,end] = unique.get((start,end),False) or required
    return [(start,end,required) for (start,end),required in unique.items()]


def lattice(text, lexicon, *, width=8, max_chars=384):
    """Create a connected raw-span DAG; explicit unknown arcs never ground concepts."""
    if not isinstance(text,str) or not any(not ch.isspace() for ch in text):
        raise ValueError("segmentation requires nonblank text")
    if not 1 <= width <= 24 or not 1 <= max_chars <= 4096:
        raise ValueError("invalid segmentation bounds")
    if len(text)>max_chars:
        raise ValueError(f"segmentation exceeds the declared {max_chars}-character bound")
    proposals = _candidate_spans(text,width)
    spellings = {text[i:j] for i,j,_ in proposals}
    lexicon.prefetch(spellings)
    senses = {form:lexicon.lookup(form) for form in sorted(spellings)}
    by_start = defaultdict(list)
    for lo,hi,required in proposals:
        surface = text[lo:hi]
        options = senses[surface]
        if options or required:
            features,pos = _shape(surface,options)
            by_start[lo].append(Edge(lo,hi,surface,options,features,pos))
    return dict(by_start)


def _order(path):
    return (-path.score, len(path.edges), tuple((edge.start,-edge.end) for edge in path.edges))


def segment(text, lexicon, weights=None, k=4, *, beam=32, width=8, max_chars=384):
    """Regenerate all bounded paths for this weight version, preserving raw offsets."""
    if type(k) is not int or type(beam) is not int or not 1 <= k <= beam <= 96:
        raise ValueError("require 1 <= k <= beam <= 96")
    edges = lattice(text,lexicon,width=width,max_chars=max_chars)
    bounds = list(range(len(text)+1))
    next_visible = len(text)
    for i in range(len(text)-1,-1,-1):
        if not text[i].isspace():
            next_visible = i
        bounds[i] = next_visible
    frontier = defaultdict(list)
    frontier[bounds[0]].append(_Path((),Counter(),0.))
    expanded = pruned = 0
    for start,spans in edges.items():
        present = sorted(frontier.pop(start,()),key=_order)
        pruned += max(len(present)-beam,0)
        for path in present[:beam]:
            prior = path.edges[-1].pos if path.edges else "BOS"
            for edge in spans:
                added = edge.features | {f"pair:{prior}>{edge.pos}":1}
                expanded += 1
                feature_counts = path.features.copy()
                feature_counts.update(added)
                new = _Path((*path.edges,edge), feature_counts, path.score+score(added,weights))
                frontier[bounds[edge.end]].append(new)
    final = sorted(frontier[len(text)],key=_order)
    topk_omitted = max(len(final)-k,0)
    trace = {"version":VERSION,"width":width,"beam":beam,"k":k,"max_chars":max_chars,
             "edge_count":sum(map(len,edges.values())),"expanded":expanded,"pruned":pruned+topk_omitted,
             "beam_pruned":pruned,"topk_omitted":topk_omitted,"completed_before_top_k":len(final),
             "enumeration_scope":"known surfaces to width; bounded shape, ASCII and unknown arcs",
             "bounded":True,"semantic_feedback":"POS transition only; grammar may rerank returned paths"}
    return [{
        "tokens":[lexicon.annotated({"id":f"t{number}","text":edge.text,"start":edge.start,"end":edge.end},
                                    edge.senses) for number,edge in enumerate(path.edges)],
        "score":score(path.features,weights),"features":dict(path.features),
        "trace":trace | {"rank":rank,"unknown_tokens":int(path.features["edge:unknown"])},
    } for rank,path in enumerate(final[:k],1)]
