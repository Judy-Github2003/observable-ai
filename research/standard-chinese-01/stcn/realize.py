"""Codex, 2026-12-03. Use the frozen E3 realizer with explicit graph and commitment evidence."""
from .io import digest, plain


def grounded_classifiers(graph, tokens, forest):
    """Carry a uniquely licensed overt classifier to the frozen wording layer."""
    from scvc02.teacher import is_a
    from sl02.nominal import _TYPES_FOR_CLASSIFIER, _china_cardinal
    nodes = forest.get("nodes",{})
    witnesses = []
    slots = {}
    for node in nodes.values():
        if node["operation"] != "quantifies":
            continue
        counted, head = (nodes[x] for x in node["children"])
        number, classifier = (nodes[x] for x in counted["children"])
        value = _china_cardinal(tokens[number["head_index"]]["text"])
        form = tokens[classifier["head_index"]]["text"]
        head_form = tokens[head["head_index"]]["text"]
        if type(value) is int and (form in _TYPES_FOR_CLASSIFIER or form == "个"):
            slots.setdefault((head_form,value),{})[tuple(node["span"])] = (form,node["id"])

    def carry(value):
        if isinstance(value,list):
            return [carry(x) for x in value]
        if not isinstance(value,dict):
            return value
        new = {key:carry(item) for key,item in value.items()}
        if new.get("kind") != "entity" or type(new.get("quantity")) is not int or new.get("classifier"):
            return new
        options = slots.get((new.get("name"),new["quantity"]),{})
        if len(options) != 1:
            return new
        span,(form,syntax_id) = next(iter(options.items()))
        # 个 is the generic overt counter. The frozen type-specific table omits it.
        licensed = form == "个" or (new.get("type") and any(
            is_a(new["type"],kind) for kind in _TYPES_FOR_CLASSIFIER[form]))
        if licensed:
            new["classifier"] = form
            witnesses.append({"classifier":form,"quantity":new["quantity"],"span":span,
                              "syntax_id":syntax_id,"engine":"SL02 typed classifier contract"})
        return new
    return carry(graph),witnesses


def render(graph, tokens=(), forest=None, *, ground_classifier=True):
    if graph is None:
        return {"state":"UNKNOWN","text":None,"steps":[]}
    from scvc02.realization import realize_detailed
    wording, patches = grounded_classifiers(graph,tokens,forest) if forest and ground_classifier else (graph,[])
    realized = plain(realize_detailed(wording))
    return {"engine":"scvc02.realization.realize_detailed", "input_graph_sha256":digest(graph),
            "wording_graph_sha256":digest(wording),"licensed_wording_choices":patches, **realized}


def grounded_diagnostic(obj):
    if set(obj) != {"id","graph"} or not isinstance(obj["graph"],dict):
        raise ValueError("Diagnostic semantic arm requires a separately supplied graphic object")
    return {"id":obj["id"],"authority":"DIAGNOSTIC_E_NO_STUDENT_CREDIT","result":render(obj["graph"])}
