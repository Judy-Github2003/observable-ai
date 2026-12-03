"""Codex, 2026-12-03. Deterministic contextual POS over separately sourced candidates."""
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from math import exp, isfinite, log, log1p
from pathlib import Path
import json
import unicodedata


POS_VERSION = "sse02.pos.v1"
UPOS = frozenset("ADJ ADP ADV AUX CCONJ DET INTJ NOUN NUM PART PRON PROPN PUNCT SCONJ SYM VERB X".split())
OPEN_HYPOTHESES = ("NOUN", "PROPN", "VERB", "ADJ", "ADV", "X")
_MARKER = frozenset({"ADP", "AUX", "CCONJ", "DET", "PART", "PRON", "SCONJ"})
_EVIDENCE_STRENGTH = {
    "UNICODE": 3.0, "STCN01-CHARACTER": 2.0, "SSE01-REVIEWED": 0.9,
    "SSE01-REVIEWED-SYNTAX": 0.8, "STCN01-REVIEWED": 0.75,
    "E3-FROZEN": 0.55, "STCN01-SHAPE": 0.18, "UD-GSDSIMP": 0.4,
}


def stable_digest(value):
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))
    return sha256(raw.encode("utf8")).hexdigest()


def parameter(label, feature):
    return label + "\x1f" + feature


def _form(token):
    return unicodedata.normalize("NFC", token["surface"])


def _shape(surface):
    types = {unicodedata.category(ch)[0] for ch in surface}
    if types == {"P"}:
        return "punct"
    if types == {"N"}:
        return "number"
    if surface.isascii():
        return "ascii"
    if surface and all("\u3400" <= ch <= "\u9fff" for ch in surface):
        return "han"
    return "mixed"


def _rank(mapping):
    return sorted(mapping, key=lambda label: (-mapping[label], label))


def _probabilities(logits, temperature=1.0):
    top = max(logits.values())
    values = {label: exp((val-top)/temperature) for label,val in logits.items()}
    norm = sum(values.values())
    return {label: val/norm for label,val in values.items()}


def _lexical_evidence(token, frequencies):
    """Return dictionary and occurrence evidence independently of contextual ranking."""
    supported = {v for v in token.get("pos_candidates", ()) if isinstance(v,str) and v in UPOS and v != "X"}
    choices = {}
    ids = {}
    for item in token.get("sense_candidates", ()):
        if not isinstance(item, dict):
            continue
        tag = item.get("pos")
        if tag in UPOS and tag != "X" and not item.get("provisional"):
            supported.add(tag)
            source = item.get("source", "")
            rating = _EVIDENCE_STRENGTH.get(source, 0.15)
            if str(item.get("confidence","")).lower() == "reviewed":
                rating = max(rating, 0.8)
            if rating >= choices.get(tag, -1):
                choices[tag] = rating
                ids[tag] = item.get("sense_id")
    supported.update(label for label,n in frequencies.items() if label in UPOS and label != "X" and n > 0)
    if frequencies.get("X", 0):
        choices.setdefault("X", 0.0)
    shape = _shape(_form(token))
    if not supported and shape in {"punct","number"}:
        trusted = "PUNCT" if shape=="punct" else "NUM"
        supported.add(trusted)
        choices[trusted] = 1.0
        ids[trusted] = "sse02:unicode:" + shape
    domain = tuple(sorted(supported | ({"X"} if frequencies.get("X",0) else set()))) or OPEN_HYPOTHESES
    max_frequency = max((frequencies.get(tag,0) for tag in domain), default=0)
    source_scores = {}
    raw_pos = token.get("preferred_pos")
    lexical_first = raw_pos if raw_pos in supported or raw_pos == "X" else "X"
    for tag in domain:
        n=frequencies.get(tag,0)
        empirical=max(-1.9,log((n+0.6)/(max_frequency+0.6))) if max_frequency else 0.
        bias=choices.get(tag,0.1)
        if tag==raw_pos and tag in supported:
            bias+=0.22
        if not supported:
            bias+=0.20 if tag=="X" else 0.
        if shape=="ascii" and not supported and tag=="X":
            bias+=0.42
        source_scores[tag]=empirical+bias
    if lexical_first == "X" and supported:
        lexical_first = next(tag for tag in _rank(source_scores) if tag in supported)
    return source_scores, supported, lexical_first, ids, shape


@dataclass(frozen=True)
class Context:
    features: tuple
    prior: dict
    provenance: frozenset
    dictionary: str
    sources: dict
    frequency: int
    shape: str


class PosModel:
    """Named local log-linear features with versioned parameters and explicit abstention."""

    def __init__(self, counts=None, weights=None, *, temperature=1., unknown_cutoff=.58, manifest=None):
        if (not isfinite(temperature) or temperature<=0 or not isfinite(unknown_cutoff)
                or not 0<unknown_cutoff<=1):
            raise ValueError("invalid POS calibration")
        self.counts = counts or {}
        self.weights = weights or {}
        self.temperature = temperature
        self.unknown_cutoff = unknown_cutoff
        self.manifest = manifest or {}

    @classmethod
    def load(cls, filename):
        payload=json.loads(Path(filename).read_bytes())
        pin=payload.pop("sha256", None)
        if pin != stable_digest(payload) or payload.pop("version",None)!=POS_VERSION:
            raise ValueError("POS checkpoint digest or version differs")
        if any(not isinstance(key,str) or not isfinite(value) for key,value in payload["weights"].items()):
            raise ValueError("invalid POS weights")
        return cls(**payload)

    def checkpoint(self):
        payload=dict(version=POS_VERSION, counts=self.counts,weights=self.weights,
                     unknown_cutoff=self.unknown_cutoff,temperature=self.temperature,manifest=self.manifest)
        return payload | {"sha256":stable_digest(payload)}

    def design(self, tokens):
        """Compute only observation-side context. Gold and parse labels are never read."""
        forms=[_form(token) for token in tokens]
        counts=[self.counts.get(word,{}) for word in forms]
        lexical=[_lexical_evidence(token,count) for token,count in zip(tokens,counts,strict=True)]
        views=[]
        for index,form in enumerate(forms):
            prior,supported,dictionary,sources,shape=lexical[index]
            left=lexical[index-1] if index else None
            right=lexical[index+1] if index+1<len(forms) else None
            lp=_rank(left[0])[0] if left else "BOS"
            rp=_rank(right[0])[0] if right else "EOS"
            lf=forms[index-1] if left else ""
            rf=forms[index+1] if right else ""
            frequency=sum(counts[index].values())
            band="0" if not frequency else "1-2" if frequency<3 else "3-15" if frequency<16 else "16+"
            features=["bias", "shape:"+shape, "len:"+str(min(len(form),5)), "freq:"+band,
                      "prev:"+lp, "next:"+rp, "邻位:"+lp+":"+rp, "dict:"+dictionary,
                      "head:"+form[:1], "tail:"+form[-1:]]
            if len(form)>1:
                features.extend(["h2:"+form[:2],"t2:"+form[-2:]])
            if frequency>=2:
                features.append("form:"+form)
            if lp in _MARKER and lf:
                features.append("left-marker:"+lf)
            if rp in _MARKER and rf:
                features.append("right-marker:"+rf)
            if left is None:
                features.append("edge:BOS")
            if right is None:
                features.append("edge:EOS")
            views.append(Context(tuple(features),prior,frozenset(supported),dictionary,sources,frequency,shape))
        return views

    def logits(self, view, *, trained=True):
        if not trained:
            return dict(view.prior)
        return {p:score+sum(self.weights.get(parameter(p,f),0.) for f in view.features)
                for p,score in view.prior.items()}

    def choice(self, view, mode="trained"):
        if mode not in {"trained","untuned","dictionary"}:
            raise ValueError("unknown POS mode")
        logits=self.logits(view,trained=mode=="trained")
        probs=_probabilities(logits,self.temperature if mode=="trained" else 1.)
        first=view.dictionary if mode=="dictionary" else _rank(probs)[0]
        if not view.provenance:
            # A class guess does not become lexical or grammar evidence.
            first="X" if mode=="dictionary" or probs.get(first,0.)<self.unknown_cutoff else first
        return first, probs.get(first,0.), logits, probs

    def analyze(self, tokens, *, mode="trained", observe=False):
        output=[]
        for token,view in zip(tokens,self.design(tokens),strict=True):
            contextual,confidence,logits,probs=self.choice(view,mode)
            highest=max(logits.values())
            lexical_probs=_probabilities(view.prior)
            flags=set(view.provenance)
            updated=token | {
                "pos_candidates":list(dict.fromkeys([p for p in token.get("pos_candidates", ()) if isinstance(p,str) and p in UPOS]+sorted(flags))),
                "pos_lexical_top1":view.dictionary,
                "pos_lexical_confidence":round(lexical_probs.get(view.dictionary,0.),8),
                "pos_contextual":contextual,"pos_context_confidence":round(confidence,8),
                "pos_confidence":round(confidence,8),"pos_unresolved":contextual=="X" or contextual not in flags,
                "pos_context_scores":{p:round(max(-8.,value-highest),8) for p,value in logits.items()},
                "pos_provisional_candidates":sorted(set(view.prior)-flags-{"X"}),
                "pos_frequency_train":view.frequency,"pos_source":f"{POS_VERSION}:{mode}",
                "pos_calibration_domain":"over candidates; provisional when source/category is absent",
            }
            if observe:
                updated["pos_trace"]={
                    "features":list(view.features),"sources":view.sources,f"model_version":POS_VERSION,
                    "dictionary_logits":view.prior,"posterior":probs,
                    "parameters": [parameter(contextual,f) for f in view.features
                                   if parameter(contextual,f) in self.weights],
                    "decision":"ATTESTED_TAG" if not updated["pos_unresolved"] else "UNKNOWN_OR_WEAK_CANDIDATE",
                }
            output.append(updated)
        return output


def finalize(tokens, selected=None, validated=False):
    """Prefer grammar only for independently certified structures; preserve the standalone result."""
    if selected is None or not validated:
        selected=[None]*len(tokens)
    if len(selected)!=len(tokens):
        raise ValueError("grammar POS cardinality differs from lexical boundaries")
    output=[]
    for token,tag in zip(tokens,selected,strict=True):
        from_grammar=validated and tag in UPOS and tag not in {"X"}
        tag=tag if from_grammar else token.get("pos_contextual") or "X"
        output.append(token | {
            "pos_selected":tag,"pos_final_source":"certified_grammar" if from_grammar else "independent_lexical",
            "pos_final_syntax_validated":from_grammar,
        })
    return output

def guarded_context(tokens):
    """Use learned POS in source gaps or rare, ambiguous high-confidence positions."""
    output=[]
    for token in tokens:
        sourced=set(token.get("pos_candidates",()))-{"X"}
        audit={"threshold":0.85,"maximum_train_frequency":5,
               "sourced_pos_count":len(sourced)}
        if not sourced or (len(sourced)>1 and token["pos_frequency_train"]<=5
                          and token["pos_context_confidence"]>=.85):
            route="trained_gap" if not sourced else "trained_rare_confident"
            output.append(token|{"pos_route":route,"pos_guard":audit})
            continue
        lexical=token["pos_lexical_top1"]
        output.append(token|{"pos_contextual":lexical,"pos_context_scores":{},
            "pos_context_confidence":token["pos_lexical_confidence"],
            "pos_confidence":token["pos_lexical_confidence"],
            "pos_unresolved":lexical=="X" or lexical not in sourced,
            "pos_source":f"{POS_VERSION}:guarded_dictionary",
            "pos_route":"dictionary_grounded","pos_guard":audit})
    return output
