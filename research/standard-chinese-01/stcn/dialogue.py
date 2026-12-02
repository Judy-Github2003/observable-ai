"""Codex, 2026-12-03. Convert explicit sentence boundaries into an isolated real SL02 session."""
from .io import digest, plain

PAIRS = {"“":"”","「":"」","『":"』","（":"）","(":")","《":"》","【":"】","[":"]"}


def sentence_parts(tokens):
    quote_stack = []
    parts = []
    current = []
    for token in tokens:
        current.append(token)
        word = token["text"]
        for mark in word:
            if quote_stack and mark == quote_stack[-1]:
                quote_stack.pop()
            elif mark in PAIRS:
                quote_stack.append(PAIRS[mark])
        if not quote_stack and word in {"。","！","？","!","?"}:
            parts.append(current)
            current = []
    if quote_stack:
        return ()
    if current:
        parts.append(current)
    # The session contract requires overt a question after at least one complete sentence.
    if not 2 <= len(parts) <= 8 or parts[-1][-1]["text"] not in {"？","?"}:
        return ()
    return parts


def conversation(engine,text,tokens,known_verbs,observer,*,budget,mode,enabled,legacy):
    from .grammar import parse
    from .bridge import integrate
    from tools.run_live import projection, memory_state
    from scvc02.engine import operator
    parts = sentence_parts(tokens)
    if not parts:
        return None
    instance = engine.session("b",max(1,budget//len(parts)))
    history, bridges, claims = [], [], []
    for index,toks in enumerate(parts):
        begin,end = toks[0]["start"],toks[-1]["end"]
        surface = text[begin:end]
        local = [tok | {"start":tok["start"]-begin,"end":tok["end"]-begin} for tok in toks]
        chart = parse(local,verb_forms=known_verbs)
        observer.turn = index
        with integrate(engine,surface,local,chart,enabled=enabled,legacy=legacy,mode=mode) as joining:
            parsed = plain(projection(instance.turn(surface,trace=True)))
            bridges.append(plain(joining.summary()))
        state = parsed.get("state") or {}
        if state.get("verified_world_write") or state.get("external_action"):
            raise RuntimeError("Research session crossed the authorised state boundary")
        accepted = parsed.get("graph") if (parsed.get("decision") or {}).get("accepted") else None
        if index < len(parts)-1:
            claims.append(accepted)
        history.append({"span":[begin,end],"status":parsed["status"],"state":state,
                        "graph_sha256":digest(accepted) if accepted else None,
                        "answer_sha256":digest(parsed["answer"]) if parsed.get("answer") else None})
    # Only a succession of actually accepted overt statements is a document projection.
    # Quantifier and quotation already remain as the inherited operator nodes.
    document = operator("sequence",*claims) if len(claims)>1 and all(claims) else None
    return parsed, {"parts":history,"bridges":bridges,"world_sha256":memory_state(instance),
                    "document":document,"operation":"SL02.CommitmentSession.turn","budget_per_turn":max(1,budget//len(parts))}
