"""Codex, 2026-12-03. Strict research entry point, independent of the production route."""
from time import perf_counter
from unicodedata import category

from .assets import digest
from stcn.input_contract import validate
from stcn.segment import segment


ARMS = frozenset({"A", "B", "C", "D", "D2", "E"})
STUDENT_ARMS = frozenset({"A", "B"})


def aligned(text, words, pos=None):
    """Align teacher boundaries to the original codepoint offsets."""
    if not isinstance(words, list) or not words or (pos is not None and len(pos) != len(words)):
        raise ValueError("missing or invalid boundaries")
    result, point = [], 0
    for index, word in enumerate(words):
        while point < len(text) and text[point].isspace():
            point += 1
        if not isinstance(word, str) or not word or not text.startswith(word, point):
            raise ValueError("teacher boundaries do not align to raw input")
        end = point + len(word)
        result.append(dict(id=f"t{index}", text=word, start=point, end=end))
        if pos is not None:
            result[-1]["pos"] = pos[index]
        point = end
    return result


def token_view(token, forced=False):
    surface = token["text"]
    senses = list(token["senses"])
    return dict(id=token["id"], surface=surface, span=[token["start"], token["end"]],
                lexeme_id="sse:lexeme:" + digest(surface)[:24],
                sense_candidates=senses, pos_candidates=list(dict.fromkeys(s["pos"] for s in senses)),
                pos_selected=token.get("pos") if forced else None, preferred_pos=token["best_pos"])


def admission(code, *, status="UNRESOLVED", syntax="UNRESOLVED", support="UNKNOWN"):
    return dict(syntax_status=syntax, status=status, support=support,
                reason_codes=[code], missing_slots=[])


def empty(text, gate, tokens=()):
    return dict(raw_text=text, tokens=list(tokens),
                syntax=dict(nodes=[], edges=[], rule_ids=[], root=None, coverage=[]),
                admission=gate, cores=[], modifiers=[], scopes=[], references=[], abstractions=[],
                unknowns=[], realization=None, def_invocations=0)


def _request(row, arm):
    allowed = {"id", "text", "tokens", "family", "stratum", "partition", "source_group"}
    if arm not in STUDENT_ARMS:
        allowed |= {"pos", "syntax_object", "core_object"}
    if set(row) - allowed or arm not in ARMS or not isinstance(row.get("id"), str):
        raise ValueError("input contract fields")
    text = row.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("empty input")
    req = dict(id=row["id"], text=text, arm="B" if arm == "B" else "C" if arm == "C" else "A")
    if arm != "B":
        req["tokens"] = aligned(text, row.get("tokens"), row.get("pos") if arm == "C" else None)
    if arm in {"D", "D2"} and not row.get("syntax_object"):
        raise ValueError("complete reference syntax object required")
    if arm == "E" and not row.get("core_object"):
        raise ValueError("reference core and modifiers required")
    validate(req)
    return req


def _parser(tokens, **kwargs):
    from .grammar import analyze
    return analyze(tokens, **kwargs)


def _semantics(result, *, core_object, disabled):
    from .cores import extract
    from .reduction import reduce_concepts
    if core_object is None:
        structure = extract(result["tokens"], result["syntax"])
    else:
        structure = core_object
    for key in ("cores", "modifiers", "scopes", "references", "unknowns"):
        result[key] = structure.get(key, [])
    reduced = reduce_concepts(result["tokens"], result["cores"], result["modifiers"], disabled=disabled)
    result["abstractions"] = reduced
    if core_object is None:
        from .cores import realize
        result["realization"] = realize(result["raw_text"], result["tokens"], result["syntax"], structure)
    return result


def predict(row, lex, seg_weights, *, arm="A", observe=False, budget=4096, weights=None,
            disabled=(), retention="ranked", feedback=False, downstream=None):
    started = perf_counter()
    text, ident = row.get("text"), row.get("id")
    events = {}
    try:
        req = _request(row, arm)
    except (KeyError, TypeError, ValueError) as exc:
        result = empty(text, admission("INPUT_CONTRACT", status="REJECT", syntax="INCOMPLETE"))
        events["input"] = {"accepted": False, "reason": str(exc)}
    else:
        events["input"] = {"accepted": True, "arm": arm, "input_id": digest([ident, text])}
        if len(text) > 384:
            result = empty(text, admission("INPUT_LENGTH_BUDGET", support="UNSUPPORTED"))
        elif arm == "E":
            tokens = [token_view(token) for token in lex.annotate(req["tokens"])]
            result = _semantics(empty(text, admission("E_REDUCTION_ONLY"), tokens),
                                core_object=row["core_object"], disabled=disabled)
        else:
            if arm == "B":
                paths = segment(text, lex, weights=seg_weights, k=4)
                choices = [(path, [token_view(token) for token in path["tokens"]]) for path in paths]
            else:
                choices = [(None, [token_view(token, arm == "C") for token in
                                   lex.annotate(req["tokens"], forced_pos=arm == "C")])]
            parsed = []
            for path, tokens in choices if feedback else choices[:1]:
                grammar = _parser(tokens, disabled=disabled, budget=budget, weights=weights,
                                  syntax_object=row.get("syntax_object"), retention=retention)
                parsed.append((path, tokens, grammar))
            if not parsed:
                raise RuntimeError("STCN lexical lattice produced no spanning path")
            path, tokens, grammar = max(parsed, key=lambda entry: (
                0.45 * (entry[2]["admission"]["status"] == "ACCEPT") + entry[0]["score"]
                if entry[0] is not None else 0))
            selected = grammar.get("pos_selected")
            if selected is not None:
                tokens = [t | {"pos_selected": p} for t, p in zip(tokens, selected, strict=True)]
            result = empty(text, grammar["admission"], grammar.get("tokens", tokens))
            result["syntax"] = grammar["syntax"]
            events["search"] = grammar.get("diagnostic", {})
            events["lexical"] = [{"id": token["id"], "span": token["span"],
                                  "selected": token["pos_selected"],
                                  "candidates": [s["sense_id"] for s in token["sense_candidates"]]}
                                 for token in result["tokens"]]
            if path is not None:
                events["segmentation"] = path["trace"] | {
                    "selected_rank": path["trace"]["rank"], "feedback": feedback,
                    "paths": [{"spans": [t["span"] for t in token_path], "score": p["score"]}
                              for p, token_path in choices]}
            if result["admission"]["status"] == "ACCEPT":
                result = _semantics(result, core_object=None, disabled=disabled)
                if downstream is not None and arm in STUDENT_ARMS:
                    result["def_projection"] = downstream(result["cores"], result["abstractions"])
                    result["def_invocations"] = 1
            for token in result["tokens"]:
                if not any(s["pos"] != "X" for s in token["sense_candidates"]):
                    result["unknowns"].append({"kind": "LEXICAL_FORM", "span": token["span"],
                                               "surface": token["surface"]})
    from .cores import render
    result.update(id=ident, arm=arm)
    result["readable_report"] = render(result)
    result["trace_id"] = digest(result)
    output = dict(result, latency_ms=(perf_counter()-started)*1000)
    if observe:
        from .observability import record
        output["observation"] = record(result, events, budget=budget)
    return output
