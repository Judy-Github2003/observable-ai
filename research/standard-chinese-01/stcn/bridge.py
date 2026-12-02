"""Codex, 2026-12-03. Feed span-constrained syntax through the frozen LocalEvents and role solver."""
from collections import Counter, defaultdict
from contextlib import contextmanager
from hashlib import sha256
from itertools import combinations, product
import json
import threading

from .grammar import POS_ALIAS


VERSION = "stcn01-bridge-1"
EVIDENCE_PREFIX = "OA:"
ACTOR_ROLES = ("agent", "mover", "speaker", "holder", "experiencer", "buyer", "recipient")
THEME_ROLES = ("theme", "object", "patient", "entity", "item", "manipulated")
CONTENT_ROLES = ("content", "message", "reason", "action", "condition", "result")
PREP_ROLES = {"从":("source",), "向":("recipient","destination","source"), "给":("recipient",),
              "由":("agent","source"), "在":("location","destination"), "到":("destination","location"),
              "于":("location",), "用":("instrument","means"), "对":("recipient","target")}
POLARITY = {"可能":"possible", "应该":"necessary", "会":"possible"}


def digest(obj):
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return sha256(raw.encode("utf-8")).hexdigest()


class Bridge:
    """Per-request explicit observer state. Evidence capture never chooses candidates."""

    def __init__(self, text, tokens, forest, enabled, legacy, mode="full"):
        from scvc02.engine import SPAN_TRANSLATION

        if mode not in {"off","counters","targeted","full"}:
            raise ValueError("unknown STCN observation mode")
        self.mode = mode
        self.enabled, self.legacy = enabled, legacy
        self.tokens = tuple(tokens)
        previous = 0
        for item in self.tokens:
            lo,hi = item["start"],item["end"]
            if not (type(lo) is int and type(hi) is int and previous <= lo < hi <= len(text)
                    and text[lo:hi] == item["text"] and not text[previous:lo].strip()
                    and not any(char.isspace() for char in item["text"])):
                raise ValueError("token contract does not exactly cover original input")
            previous = hi
        if text[previous:].strip() or len({x["id"] for x in self.tokens}) != len(self.tokens):
            raise ValueError("missing terminal coverage or duplicated token identity")
        self.forest = forest
        self.nodes = forest["nodes"]
        spans = [0]
        for char in text:
            spans.append(spans[-1] + (0 if char.isspace() else len(char.translate(SPAN_TRANSLATION))))
        self.raw_to_compact = tuple(spans)
        self.surface = "".join(x for x in text if not x.isspace()).translate(SPAN_TRANSLATION)
        self.parse_surface = self.surface.rstrip("。！？!")
        if self.parse_surface.endswith(("吗","么")) and not self.parse_surface.endswith("什么"):
            self.parse_surface = self.parse_surface[:-1]
        self.boundaries = {self.raw_to_compact[x[k]] for x in tokens for k in ("start","end")}
        self.forced_pos = {}
        for token in self.tokens:
            begin,end = (self.raw_to_compact[token[k]] for k in ("start","end"))
            if token.get("pos"):
                self.forced_pos[begin] = end, POS_ALIAS.get(token["pos"], token["pos"])
        self.by_clause, self.by_np = defaultdict(list), defaultdict(list)
        for node in self.nodes.values():
            target = self.by_clause if node["category"] == "S" and node["operation"] == "subject" else (
                self.by_np if node["category"] == "NP" else None)
            if target is not None:
                target[self.span(node)].append(node)
        for group in (self.by_clause, self.by_np):
            for key in group:
                group[key].sort(key=lambda n:(bool(n["pending"]), -n["score"], n["id"]))
        self.phrase_roots = set()
        for identity in forest["roots"]:
            root = self.nodes[identity]
            if root["rule"] == "STCN01:phrase-ending":
                root = self.children(root)[0]
            if root["category"] == "NP" and self.span(root) == (0, len(self.parse_surface)):
                self.phrase_roots.add(root["id"])
        self.phrase_values = {}
        self.counts = Counter()
        self.events = []
        self.receipt_cap = 320
        self.dropped = 0
        self._reported = set()
        self.graphs = set()

    def span(self, node):
        a,b = node["span"]
        return self.raw_to_compact[a], self.raw_to_compact[b]

    def children(self, node):
        return [self.nodes[key] for key in node["children"]]

    def head(self, node):
        return self.tokens[node["head_index"]]

    def matches(self, work):
        return work.text in (self.parse_surface, self.surface)

    def exact(self, span):
        return span[0] in self.boundaries and span[1] in self.boundaries

    def predicate_window(self, span):
        return self.exact(span) and (
            span[0] not in self.forced_pos or self.forced_pos[span[0]][1] in {"VERB","AUX","ADJ"}
        )

    def note(self, work, stage, kind, code, span, details=None):
        self.counts[code] += 1
        observer = getattr(work,"fda",None)
        if observer is not None:
            observer.event(stage,kind,code,details if observer.full else None,work,span)
        if self.mode in {"off", "counters"}:
            return
        if self.mode == "targeted" and kind not in {"REJECT","PRUNE","COMPOSE"}:
            return
        if len(self.events) == self.receipt_cap:
            self.dropped += 1
            return
        self.events.append({"stage":stage,"kind":kind,"code":code,"span":span,"detail":details})

    def starts(self, work):
        digest_text = digest(work.text)
        if digest_text in self._reported:
            return
        self._reported.add(digest_text)
        points = sorted(self.boundaries)
        detail = {"boundary_count":len(points),"exact_head_tokens":len(self.tokens),
                  "boundary_sha256":digest(points),"forest_roots":list(self.forest["roots"]),
                  "forest_spans":len(self.by_np) + len(self.by_clause)}
        self.note(work,"stcn_input","LOOKUP","ACTIVE_BOUNDARY_CONTRACT",(0,len(work.text)),detail)

    @property
    def nominal_values(self):
        """Actual frozen-validator-qualified entity descriptions for the full NP."""
        return sorted(self.phrase_values.values(),
                      key=lambda row:(not row["certain"], -row["score"], row["graph_sha256"]))

    @property
    def phrase_graph(self):
        rows = self.nominal_values
        if not rows or len(rows) > 1 and (
            rows[0]["certain"], rows[0]["score"]
        ) == (rows[1]["certain"], rows[1]["score"]):
            return None
        return rows[0]["graph"]

    def remember_phrase(self, work, span, noun, chart_node=None):
        if not self.phrase_roots or span != (0,len(self.parse_surface)):
            return
        graph = noun.graph
        if graph.get("kind") != "entity" or graph.get("type") in (None,"entity","unknown"):
            return
        if chart_node is not None and chart_node["id"] not in self.phrase_roots:
            return
        identity = digest(graph)
        previous = self.phrase_values.get(identity)
        if previous and (chart_node is None or previous["origin"] == "chart"):
            return
        check = work.engine.validator.validate(graph,noun.evidence,text=work.text,
                                               construction="stcn-typed-phrase")
        if not check.valid:
            return
        self.phrase_values[identity] = {"graph":graph,"graph_sha256":identity,"span":span,
            "syntax_id":chart_node["id"] if chart_node else sorted(self.phrase_roots)[0],
            "origin":"chart" if chart_node else "inherited_explicit_nominal",
            "evidence":list(noun.evidence),"score":noun.score,"certain":noun.certain,
            "validator_issues":[item.code for item in check.issues]}

    def summary(self):
        return {"version":VERSION, "enabled":self.enabled, "legacy":self.legacy, "mode":self.mode,
                "counts":dict(self.counts) if self.mode != "off" else {},
                "events":self.events, "events_dropped":self.dropped, "receipt_cap":self.receipt_cap,
                "graph_sha256":sorted(self.graphs) if self.mode != "off" else [],
                "boundary_points":len(self.boundaries), "forest_limits":self.forest["limits"],
                "capture_complete":not self.dropped, "source":"current run on frozen semantic candidate route"}


def _vp(bridge, node):
    """Read overt syntax only. The frame still owns thematic-role semantics."""
    op = node["operation"]
    children = bridge.children(node)
    if op in {"predicate","attribute-predicate"}:
        return {"head":bridge.span(node),"objects":[],"phrases":[],"aspect":None,
                "polarity":[],"voice":"active","front":None,"unsupported":[]}
    if not children:
        return None
    child = next((x for x in children if x["category"]=="VP"),None)
    state = _vp(bridge, child) if child else None
    if state is None:
        return None
    if op in {"object","clausal-object"}:
        state["objects"].append((bridge.span(children[1]), op == "clausal-object"))
    elif op == "aspect":
        state["aspect"] = bridge.head(children[1])["text"]
    elif op == "negates":
        state["polarity"].insert(0,"negation")
    elif op == "modal":
        marker = bridge.head(children[0])["text"]
        if marker in POLARITY:
            state["polarity"].insert(0,POLARITY[marker])
        elif marker not in {"将","会"}:
            state["unsupported"].append("unlicensed-modality")
        else:
            # Future is a scope marker, never an assertion of current fact.
            state["polarity"].insert(0,"possible")
    elif op == "adverbial":
        state["polarity"].insert(0,"adverb:" + bridge.head(children[0])["text"])
    elif op == "manner-adverbial":
        state["polarity"].insert(0,"adverb:" + bridge.head(children[0])["text"])
    elif op in {"pre-verbal-pp","post-verbal-pp"}:
        pp = children[0] if op == "pre-verbal-pp" else children[1]
        marker,arg = bridge.children(pp)
        state["phrases"].append((bridge.head(marker)["text"],bridge.span(arg)))
    elif op in {"disposal","passive"}:
        if state["voice"] != "active":
            state["unsupported"].append("nested-voice")
        marker, np = bridge.children(children[0])
        state.update(voice=op, front=bridge.span(np))
    elif op == "short-passive":
        state.update(voice=op, front=None)
    else:
        # Complements and coordinated predicates are preserved in the forest.
        # They cannot silently disappear from a complete semantic candidate.
        state["unsupported"].append(op)
    return state


def _slot_sets(frame, state, subject):
    roles = {r.name:r for r in frame.roles}
    if not roles or state["unsupported"] or state["voice"]=="short-passive":
        return ()
    spans = {}
    reserved = set()
    leading = frame.roles[0].name
    if state["voice"] in {"passive","disposal"}:
        actor = next((r for r in ACTOR_ROLES if r in roles),None)
        theme = next((r for r in THEME_ROLES if r in roles),None)
        if actor is None or theme is None:
            return ()
        if state["voice"]=="passive":
            spans.update({actor:state["front"],theme:subject})
        else:
            spans.update({actor:subject,theme:state["front"]})
    else:
        spans[leading] = subject
    for marker, span in state["phrases"]:
        key = next((r for r in PREP_ROLES.get(marker,()) if r in roles and r not in spans),None)
        if key is None:
            # A non-frame PP still belongs to the syntax. The bridge therefore
            # abstains rather than silently dropping a condition/location.
            return ()
        spans[key]=span
    objects = state["objects"]
    if len(objects) == 2 and {"theme","recipient"} <= roles.keys() and {"theme","recipient"}.isdisjoint(spans):
        if not any(clausal for _,clausal in objects):
            # Mandarin overt double-object: first recipient, second theme.
            spans.update(recipient=objects[0][0],theme=objects[1][0])
        else:
            return ()
    else:
        for span, clausal in objects:
            key = next((r.name for r in frame.roles
                        if r.name not in spans and r.name != "source" and
                        ((r.name in CONTENT_ROLES or bool({"event","proposition"} & set(r.types))) == clausal)),None)
            if key is None:
                return ()
            spans[key]=span
    if any(not role.optional and role.name not in spans for role in frame.roles):
        return ()
    for a,b in combinations(spans.values(), 2):
        if a[0] < b[1] and b[0] < a[1]:
            return ()
    return tuple((r.name,spans[r.name]) for r in frame.roles if r.name in spans)


def _clause_candidates(work, bridge, lo, hi):
    from sl02.source_frames import source_anchors, source_layouts
    
    if not bridge.matches(work) or work.exhausted or work.lane != "primary":
        return
    bridge.starts(work)
    nodes = bridge.by_clause.get((lo,hi),())
    if not nodes:
        return
    anchors = list(work.frame_anchors(lo,hi))
    if getattr(work.engine,"sl02_source_layouts",False):
        anchors += [item for item in source_anchors(work.engine,work.text,lo,hi)
                    if bridge.predicate_window(item[:2])]
    seen = set()
    attempts = 0
    for node in nodes[:8]:
        subject, vp = bridge.children(node)
        state = _vp(bridge,vp)
        if state is None:
            continue
        for start,stop,frame in anchors:
            if state["head"] != (start,stop):
                continue
            slots = _slot_sets(frame,state,bridge.span(subject))
            if not slots or any(not bridge.exact(span) for _,span in slots):
                bridge.note(work,"stcn_binding","REJECT","GRAMMAR_FRAME_PRECONDITION",(lo,hi),
                            {"syntax_id":node["id"],"frame":frame.key,"anchor":[start,stop]})
                continue
            candidate = frame.key,slots,state["aspect"],tuple(state["polarity"])
            if candidate in seen:
                continue
            seen.add(candidate)
            name = "stcn-" + state["voice"]
            evidence = (EVIDENCE_PREFIX + node["rule"],EVIDENCE_PREFIX + "STCN01:syntax:" + node["id"])
            form = work.text[start:stop]
            guarded = frame.key.startswith("sl02-src:") or (frame.key,form) in getattr(work.engine,"sl02_gated_aliases",())
            if guarded:
                licensed = next((h for h in source_layouts(work.engine,work.text,lo,hi,start,stop,frame)
                                 if dict(h.slots)==dict(slots) and h.aspect==state["aspect"]
                                 and tuple(h.polarity)==tuple(state["polarity"])),None)
                if licensed is None:
                    bridge.note(work,"stcn_binding","REJECT","SOURCE_CONTRACT_LAYOUT_MISMATCH",(lo,hi),
                                {"syntax_id":node["id"],"frame":frame.key,"anchor":[start,stop]})
                    continue
                name = licensed.key
                evidence += tuple(licensed.evidence)
            attempts += 1
            if attempts > 12 or work.exhausted:
                bridge.note(work,"stcn_binding","PRUNE","GRAMMAR_BINDING_CAP",(lo,hi),
                            {"offered":attempts,"cap":12})
                return
            bridge.note(work,"stcn_syntax","PROPOSE","SYNTAX_TO_FRAME_LAYOUT",(lo,hi),
                        {"syntax_id":node["id"],"frame":frame.key,"anchor":[start,stop],"slots":slots})
            emitted = tuple(work._emit_layout(frame,lo,hi,start,stop,name,slots,state["aspect"],
                                               tuple(state["polarity"]),evidence))
            if not emitted:
                bridge.note(work,"stcn_binding","REJECT","SOLVER_NO_CANDIDATE",(lo,hi),
                            {"syntax_id":node["id"],"frame":frame.key,"slots":slots,
                             "reason":"see existing role-domain/constraint receipts"})
            for result in emitted:
                graph_id = digest(result.graph)
                bridge.graphs.add(graph_id)
                bridge.note(work,"stcn_binding","COMPOSE","FROZEN_SOLVER_GRAPH",(lo,hi),
                            {"syntax_id":node["id"],"graph_sha256":graph_id,"frame":frame.key,
                             "slots":slots,"complete":result.complete})
                yield result


def _typed_chart_nominals(work, bridge, lo, hi):
    from scvc02.engine import Nominal, entity
    from scvc02.teacher import is_a
    from sl02.nominal import _TYPES_FOR_CLASSIFIER, _china_cardinal, _common_type
    
    for node in bridge.by_np.get((lo,hi),())[:8]:
        op = node["operation"]
        if op not in {"quantifies","localizes","possesses","modifies","coordinate-np"}:
            continue
        # Helpers are charged against the same engine work budget. Descendant
        # spans always shrink and inherited candidates remain typed.
        if not work.tick("stcn_nominal"):
            break
        left,right = bridge.children(node)
        reference = EVIDENCE_PREFIX + node["rule"]
        if op == "quantifies":
            num,clf = bridge.children(left)
            label = bridge.head(clf)["text"]
            count = _china_cardinal(bridge.head(num)["text"])
            if type(count) is not int or count < 0:
                continue
            kinds = _TYPES_FOR_CLASSIFIER.get(label,())
            for noun in work.nominal(*bridge.span(right))[:4]:
                graph = noun.graph
                if graph.get("kind") != "entity" or "quantity" in graph or not any(
                    is_a(graph.get("type"),kind) for kind in kinds
                ):
                    continue
                yield Nominal(dict(graph, quantity=count,classifier=label),noun.score+1,
                              (*noun.evidence,reference),noun.certain), node
        elif op == "localizes":
            locative = bridge.head(right)["text"]
            for noun in work.nominal(*bridge.span(left))[:4]:
                graph = noun.graph
                if graph.get("kind") != "entity" or not noun.certain or not any(
                    is_a(graph.get("type"),kind) for kind in ("location","container","furniture")
                ):
                    continue
                # This identifies a qualified region, not a unique referent.
                name = graph["name"] + locative
                value = entity(name,"location",graph.get("modifiers",()))
                value["uncertain"] = True
                yield Nominal(value,noun.score,(*noun.evidence,reference),False), node
        elif op == "possesses":
            owner,_ = bridge.children(left)
            for noun,giver in product(work.nominal(*bridge.span(right))[:3],
                                       work.nominal(*bridge.span(owner))[:3]):
                if noun.graph.get("kind") != "entity" or giver.graph.get("kind")!="entity":
                    continue
                if "owner" in noun.graph or not giver.certain or not is_a(giver.graph.get("type"),"social"):
                    continue
                yield Nominal(dict(noun.graph, owner=giver.graph),noun.score+1,
                              (*noun.evidence,*giver.evidence,reference),noun.certain), node
        elif op == "modifies":
            modifier = bridge.head(left)["text"]
            # Source/use restrictions belong to the frozen modifier contracts.
            # Reuse _materialize only for plans aligned to the actual daughters.
            if not hasattr(work,"_sl02_plans"):
                continue
            plans = work._sl02_plans(lo,hi)
            for plan in plans:
                if plan.rule == "modifier" and plan.children == (bridge.span(right),) and plan.rule_spec.surface == modifier:
                    for noun,_ in work._materialize(plan,lo,hi):
                        yield noun,node
        elif op == "coordinate-np":
            member, marker = bridge.children(left)
            if bridge.head(marker)["text"] not in {"和","与","及"}:
                continue
            for a,b in product(work.nominal(*bridge.span(member))[:3],work.nominal(*bridge.span(right))[:3]):
                if a.graph.get("kind") != "entity" or b.graph.get("kind") != "entity":
                    continue
                kind = _common_type(a.graph.get("type"),b.graph.get("type"))
                members = [*a.graph.get("members",(a.graph,)),*b.graph.get("members",(b.graph,))]
                if kind is None or len(members)>4:
                    continue
                graph = entity(work.text[lo:hi],kind,quantity=len(members))
                graph.update(members=members,uncertain=True)
                yield Nominal(graph,max(a.score,b.score),(*a.evidence,*b.evidence,reference),False),node


_PATCH_LOCK = threading.RLock()


def _analysis(base,bridge):
    class StandardChineseWork(base):
        def frame_anchors(self, lo, hi):
            raw = super().frame_anchors(lo,hi)
            if not bridge.matches(self):
                return raw
            split = tuple(row for row in raw if bridge.exact(row[:2]))
            selected = tuple(row for row in split if bridge.predicate_window(row[:2]))
            if len(split)!=len(raw):
                bridge.note(self,"stcn_input","REJECT","ANCHOR_SPLITS_TOKEN",(lo,hi),
                            {"discarded":len(raw)-len(split)})
            if len(selected)!=len(split):
                bridge.note(self,"stcn_input","REJECT","ANCHOR_FORCED_POS_CONFLICT",(lo,hi),
                            {"discarded":len(split)-len(selected)})
            return selected

        def nominal(self, lo, hi):
            if not bridge.matches(self):
                return super().nominal(lo,hi)
            if not bridge.exact((lo,hi)):
                bridge.note(self,"stcn_input","REJECT","NOMINAL_SPLITS_TOKEN",(lo,hi))
                return ()
            forced = bridge.forced_pos.get(lo)
            if forced and forced[0] == hi and forced[1] in {"VERB","AUX","ADP","SCONJ","CCONJ","PUNCT"}:
                bridge.note(self,"stcn_input","REJECT","NOMINAL_FORCED_POS_CONFLICT",(lo,hi),
                            {"pos":forced[1]})
                return ()
            inherited = super().nominal(lo,hi)
            if self.exhausted or (lo,hi) not in bridge.by_np:
                return inherited
            # Work-local cache keeps the actual proposal cost deterministic.
            cache = self.__dict__.setdefault("stcn_nominal_cache",{})
            if (lo,hi) not in cache:
                by_graph = {digest(row.graph):row for row in inherited}
                for noun in inherited:
                    bridge.remember_phrase(self,(lo,hi),noun)
                for noun,node in _typed_chart_nominals(self,bridge,lo,hi):
                    identity = digest(noun.graph)
                    bridge.remember_phrase(self,(lo,hi),noun,node)
                    if identity in by_graph:
                        bridge.note(self,"stcn_nominal","COMPOSE","CHART_CONFIRMS_TYPED_NOMINAL",(lo,hi),
                                    {"syntax_id":node["id"],"object_sha256":identity})
                        continue
                    if len(by_graph) >= max(len(inherited),getattr(self.engine,"sl02_nominal_cap",12)):
                        bridge.note(self,"stcn_nominal","PRUNE","CHART_NOMINAL_CAP",(lo,hi))
                        break
                    by_graph[identity] = noun
                    bridge.note(self,"stcn_nominal","COMPOSE","CHART_TO_TYPED_NOMINAL",(lo,hi),
                                {"syntax_id":node["id"],"object_sha256":identity,
                                 "evidence":list(noun.evidence),"type":noun.graph.get("type")})
                cache[lo,hi]=tuple(by_graph.values())
            return cache[lo,hi]

        def constraint(self,lo,hi):
            if bridge.matches(self):
                if bridge.phrase_roots and (lo,hi) == (0,len(bridge.parse_surface)):
                    self.nominal(lo,hi)
                yield from _clause_candidates(self,bridge,lo,hi)
                if not bridge.legacy:
                    return
            yield from super().constraint(lo,hi)

        def chart(self,lo,hi):
            if bridge.matches(self):
                if bridge.phrase_roots and (lo,hi) == (0,len(bridge.parse_surface)):
                    self.nominal(lo,hi)
                yield from _clause_candidates(self,bridge,lo,hi)
                if not bridge.legacy:
                    return
            yield from super().chart(lo,hi)

    return StandardChineseWork


@contextmanager
def integrate(engine,text,tokens,forest,*,enabled=True,legacy=True,mode="full"):
    """Install the candidate route for this request; preserve the original engine."""
    bridge = Bridge(text,tokens,forest,enabled,legacy,mode)
    if not enabled:
        yield bridge
        return
    keys = ("analysis_type","fda_work_type","recovery_type")
    if not all(hasattr(engine,key) for key in keys):
        raise TypeError("expected frozen E3/FR01 FDA-capable engine")
    with _PATCH_LOCK:
        original = {key:getattr(engine,key) for key in keys}
        try:
            for key,base in original.items():
                setattr(engine,key,_analysis(base,bridge))
            yield bridge
        finally:
            for key,base in original.items():
                setattr(engine,key,base)
