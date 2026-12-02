"""Codex, 2026-12-02. Reversible, branch-local use of graded semantic graphs."""
from dataclasses import asdict, dataclass, replace
from hashlib import sha256
import json
from math import isfinite
import re

from scvc02.discourse import correction_prefix
from scvc02.engine import SPAN_TRANSLATION, canonical
from scvc02.scope import proposals
from scvc02.teacher import is_a


AUTHORITY = "user_asserted_hypothesis"
LOCATION = "location"
EFFECTS = {
    "place": (LOCATION, "theme", "location"),
    "located": (LOCATION, "theme", "location"),
    "contains": (LOCATION, "theme", "container"),
    "transfer": ("holding", "theme", "recipient"),
    "gift": ("holding", "theme", "recipient"),
    "return": ("holding", "theme", "recipient"),
    "possess": ("holding", "theme", "holder"),
    "belongs-to": ("ownership", "theme", "holder"),
}
FACTIVE_JOIN = {"and", "sequence"}
UNKNOWN_TYPES = {None, "", "any", "entity", "unknown"}
WH_WORDS = ("什么", "哪里", "哪儿", "谁", "多少")
PRONOUNS = {"他", "她", "它", "他们", "她们", "它们", "这", "那", "其"}
INTRODUCTION = ("一", "另", "某", "另外", "新")
DEICTIC = ("这", "那")
SCOPE_HEADS = ("如果", "假如", "倘若", "倘然", "一旦", "要是", "万一", "除非", "只要",
               "只有", "即使", "哪怕", "据说", "传闻", "听说", "有人说", "我猜", "是否", "请")
FUTURE = ("将来", "明天", "以后会", "下个月", "打算", "准备")
NONFACTIVE_CUES = ("没有", "并不", "未曾", "不曾", "也许", "可能", "大概", "或许", "未必",
                  "不一定", "难道", "会不会", "未能", "不再", "或者", "要么")
TIME_CUES = ("前天", "昨天", "今天", "昨晚", "上星期", "上周", "去年", "下周", "明年",
              "以前", "原先", "曾经", "当时")
QUOTE_MARKS = frozenset('“”‘’「」『』"')
CRITICAL_SCOPE = frozenset(("MISSING_OPERATOR_EVIDENCE", "INVALID_SCOPE_SPAN",
                            "SCOPE_CYCLE", "OPERATOR_ARITY", "OPERATOR_OPERAND_TYPE"))


def _key(value):
    return sha256(canonical(value).encode("utf-8")).hexdigest()[:20]


def _surface(text):
    return "".join(c for c in text if not c.isspace()).translate(SPAN_TRANSLATION)


def _score(row):
    value = row.get("graded_score", row.get("score", 0))
    return value if isinstance(value, (int, float)) and isfinite(value) else float("-inf")


@dataclass(frozen=True, slots=True)
class Referent:
    identity: str
    descriptor: str
    name: str
    node: str
    introduced_at: str


@dataclass(frozen=True, slots=True)
class Claim:
    relation: str
    subject: str
    value: str
    time: str
    assertion: str
    turn: str
    candidate: str
    evidence: tuple[str, ...]
    dependencies: tuple[str, ...]
    authority: str = AUTHORITY
    polarity: str = "positive"

    @property
    def slot(self):
        return self.relation, self.subject, self.time


@dataclass(frozen=True, slots=True)
class Assertion:
    predicate: str
    roles: tuple[tuple[str, str], ...]
    time: str
    turn: str
    candidate: str
    evidence: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class World:
    choices: tuple[str, ...] = ()
    mentions: tuple[Referent, ...] = ()
    claims: tuple[Claim, ...] = ()
    assertions: tuple[Assertion, ...] = ()
    score: float = 0.0


@dataclass(frozen=True, slots=True)
class RawTurn:
    identity: str
    text: str


def _descriptor(node):
    """Preserve lexical and descriptive identity for a possible discourse link."""
    if not isinstance(node, dict) or node.get("kind") != "entity":
        return None
    name, typ = node.get("name"), node.get("type")
    quantity = node.get("quantity")
    if (not isinstance(name, str) or not name or name in PRONOUNS or typ in UNKNOWN_TYPES
            or node.get("uncertain") or node.get("relative") or node.get("attributed_to")
            or quantity is not None and quantity != 1
            or str(node.get("determiner") or "").startswith(("每", "所有", "一些", "有些"))):
        return None
    return canonical({k: node.get(k) for k in ("name", "type", "sense", "modifiers", "entity_profile")})


def _explicit_id(node):
    return node.get("entity_id") or node.get("referent_id")


def _matches(world, node, descriptor):
    if explicit := _explicit_id(node):
        return tuple(e for e in world.mentions if e.identity == explicit)
    return tuple(e for e in world.mentions if e.descriptor == descriptor)


def _resolve(world, node, *, accepted_reference=False, creation=None):
    descriptor = _descriptor(node)
    if descriptor is None:
        return None, "UNSUPPORTED_ENTITY_DESCRIPTOR"
    matches = _matches(world, node, descriptor)
    name, determiner = node["name"], str(node.get("determiner") or "")
    introduces = node.get("quantity") == 1 or determiner.startswith(INTRODUCTION)
    if not introduces and (_explicit_id(node) or accepted_reference or determiner.startswith(DEICTIC)):
        if len(matches) == 1:
            existing = matches[0]
            if existing.descriptor == descriptor:
                return existing, "UNIQUE_BRANCH_REFERENCE"
            return None, "EXPLICIT_ID_DESCRIPTOR_CONFLICT"
        if len(matches) > 1:
            return None, "COMPETING_REFERENTS"
    if creation is None or determiner.startswith(DEICTIC):
        return None, "NO_ANCHORED_REFERENT"
    turn, path, surface = creation
    identity = _explicit_id(node) or "m:" + _key([turn, path, descriptor])
    if any(e.identity == identity and e.descriptor != descriptor for e in world.mentions):
        return None, "EXPLICIT_ID_DESCRIPTOR_CONFLICT"
    modifiers = node.get("modifiers") or ()
    if modifiers and all(isinstance(part, str) for part in modifiers):
        overt = "".join(modifiers) + name
        if overt in surface:
            # Answer with the actually uttered mention. This is an output
            # projection, and preserves separate senses and identities.
            name = overt
    return Referent(identity, descriptor, name, canonical(node), turn), "NEW_DISCOURSE_MENTION"


def _relevant_issues(row, path, expected):
    for issue in row.get("issues", ()):
        issue_path = tuple(issue.get("path", ()))
        code = issue.get("code")
        if issue_path == path or (
            code in CRITICAL_SCOPE and path[:len(issue_path)] == issue_path
        ):
            yield code
        elif any(issue_path[:len(slot)] == slot for slot in expected):
            yield code


def _blocked_surface(text, frame):
    if not text:
        return False
    if text.startswith(SCOPE_HEADS) or set(text) & QUOTE_MARKS:
        return True
    if any(cue in text for cue in (*NONFACTIVE_CUES, *FUTURE)):
        return True
    if any(p in text for p in ("说过", "声称", "表示", "告诉", "转述", "听说", "有人说")):
        return True
    # A bare single-character cue requires an overt event anchor nearby.
    anchor = "|".join(re.escape(form) for form in sorted(frame.forms, key=lambda f: (-len(f), f)) if form)
    if not anchor:
        return False
    if re.search(r"(?:^|[，；])(?:别|不要|不得|请)", text):
        return True
    if re.search(r"(?:不|没|未|别)(?:(?:把|被)[^，；。]{0,24})?(?:" + anchor + r")", text):
        return True
    if frame.effect and re.search(r"(?:说|称)[\u4e00-\u9fff]{0,9}(?:" + anchor + r")", text):
        return True
    return False


def _time(text, event):
    roles = event.get("roles", {})
    explicit = {k: roles[k] for k in ("time", "date", "duration") if k in roles}
    lexical = [cue for cue in TIME_CUES if cue in text]
    if explicit or lexical or event.get("time") or event.get("temporal") or event.get("aspect") == "过":
        return _key([explicit, lexical, event.get("time"), event.get("temporal"),
                     event.get("aspect") if event.get("aspect") == "过" else None])
    return ""


def _slots(row, event, path, roles):
    nodes = event.get("roles", {})
    expected = tuple((*path, "roles", name) for name in roles)
    return not tuple(_relevant_issues(row, path, expected)) and all(name in nodes for name in roles)


def _attested(row, frame):
    if row.get("hard_rejected") or row.get("hard_rejections") or not row.get("evidence"):
        return False
    return bool(set(row["evidence"]).intersection(frame.evidence))


def _parts(graph, surface, row, path=()):
    """Read only positive, scoped clauses with disjoint licensed operands."""
    if graph.get("kind") == "event":
        yield graph, surface, path, "affirmative"
        return
    op, children = graph.get("operator"), graph.get("args", ())
    if op == "correction" and len(children) == 1 and children[0].get("kind") == "event" and not path:
        clean = surface.rstrip("。！？!")
        begin = correction_prefix(clean, 0, len(clean))
        if begin is not None and "T:explicit-correction" in row.get("evidence", ()):
            yield children[0], surface[begin:], ("args", 0), "correction"
        return
    if op in {"negation", "not_actual"} and len(children) == 1 and children[0].get("kind") == "event":
        yield children[0], surface, (*path, "args", 0), "denial"
        return
    if op not in FACTIVE_JOIN or len(children) != 2 or surface.startswith(SCOPE_HEADS):
        return
    possibilities = {(p.left, p.right) for p in proposals(surface, 0, len(surface))
                     if p.operator == op and p.contract_id in row.get("evidence", ())}
    if len(possibilities) != 1:
        return
    spans = next(iter(possibilities))
    for index, (child, (begin, end)) in enumerate(zip(children, spans)):
        yield from _parts(child, surface[begin:end], row, (*path, "args", index))


def _subject_role(frame, effect, role):
    # Bare noun anaphora is licensed in fact/query subjects, not a new
    # placement's theme. Deictics and actual parser-bound IDs are separate.
    return ((effect and role == effect[2])
            or (frame.effect in {"located", "possess", "belongs-to", "contains"}
                and role in {"theme", "item", "holder", "container"}))


def _bind(event, path, frame, world, row, turn, surface, *, correction=False):
    nodes = event.get("roles", {})
    effect = EFFECTS.get(frame.effect)
    bound, reasons = {}, {}
    for slot in frame.roles:
        node = nodes.get(slot.name)
        if not _slots(row, event, path, (slot.name,)) or not slot.accepts(node):
            continue
        mention, reason = _resolve(world, node, accepted_reference=_subject_role(frame, effect, slot.name),
                                   creation=None if correction and effect and slot.name == effect[1]
                                   else (turn, (*path, slot.name), surface))
        if mention:
            bound[slot.name] = mention
        reasons[slot.name] = reason
    return bound, reasons


def _append_assertion(world, frame, event, surface, path, correction, row, turn, candidate):
    if (not _attested(row, frame) or not any(form in surface for form in frame.forms)
            or _blocked_surface(surface, frame)):
        return world, {"path": path, "outcome": "UNSUPPORTED_ASSERTION_SCOPE_OR_FRAME"}
    # No unmarked imperatives as premises. Perfective evidence licenses an
    # omitted actor; a visible but contradictory actor is a different issue.
    nodes = event.get("roles", {})
    if frame.effect in {"place", "transfer", "gift", "return"}:
        actor = next((r for r in frame.roles if r.name in {"agent", "actor"}), None)
        if actor and ("agent" in nodes or "actor" in nodes):
            if not _slots(row, event, path, (actor.name,)) or not actor.accepts(nodes.get(actor.name)):
                return world, {"path": path, "outcome": "UNTRUSTED_VISIBLE_ACTOR"}
        elif event.get("aspect") != "了" and "已经" not in surface:
            return world, {"path": path, "outcome": "UNMARKED_SUBJECTLESS_ACTION"}
    bound, reasons = _bind(event, path, frame, world, row, turn, surface, correction=correction)
    effect = EFFECTS.get(frame.effect)
    time = _time(surface, event)
    evidence = tuple(sorted(set(row["evidence"])))
    claims = world.claims
    old = ()
    if effect and all(name in bound for name in effect[1:]):
        relation, subject_role, value_role = effect
        subject, value = bound[subject_role], bound[value_role]
        if subject.identity == value.identity:
            return world, {"path": path, "outcome": "SELF_REFERENTIAL_EFFECT"}
        claim = Claim(relation, subject.identity, value.identity, time, frame.key, turn, candidate,
                      evidence, tuple(sorted({p.introduced_at for p in (subject, value)
                                              if p.introduced_at != turn})))
        if correction:
            old = tuple(c for c in claims if c.slot == claim.slot
                        and (c.polarity == "positive" or c.value == claim.value))
            if relation != LOCATION or not old:
                return world, {"path": path, "outcome": "NO_EXACT_PRIOR_SLOT_FOR_CORRECTION"}
            claims = tuple(c for c in claims if c not in old)
        claims += (claim,)
    elif correction:
        return world, {"path": path, "outcome": "CORRECTION_ROLE_UNBOUND", "bindings": reasons}
    if not bound:
        return world, {"path": path, "outcome": "NO_SUPPORTED_LOCAL_ROLE", "bindings": reasons}
    mention_map = {p.identity: p for p in world.mentions}
    mention_map.update((p.identity, p) for p in bound.values())
    assertion = Assertion(frame.key, tuple(sorted((role, p.identity) for role, p in bound.items())),
                          time, turn, candidate, evidence)
    # Exact event queries must not revive stale location claims after a repair.
    superseded = {c.turn for c in old}
    assertions = tuple(a for a in world.assertions
                       if not (a.turn in superseded and a.predicate in {"located", "place", "contain"}
                               and dict(a.roles).get("theme") == claim.subject)) if old else world.assertions
    world = replace(world, claims=claims, mentions=tuple(mention_map.values()),
                    assertions=assertions + (assertion,))
    return world, {"path": path, "outcome": "APPLIED", "bindings": reasons,
                   "frame": frame.key, "retracted_claims": [asdict(c) for c in old],
                   "assertion": asdict(assertion)}


def _append_denial(world, frame, event, surface, path, row, turn, candidate):
    """Store a signed counterclaim only for an overt, unmodalized location denial."""
    anchor = "|".join(re.escape(form) for form in frame.forms if form)
    cues = tuple(cue for cue in NONFACTIVE_CUES if cue not in {"没有", "并不", "未曾", "不曾"})
    if (frame.effect != "located" or not _attested(row, frame)
            or surface.startswith(SCOPE_HEADS) or set(surface) & QUOTE_MARKS
            or any(cue in surface for cue in (*cues, *FUTURE, "说", "称", "表示", "转述"))
            or not anchor or not re.search(r"(?:并不|并没有|没有|未曾|不曾|不|没|未)(?:" + anchor + r")", surface)
            or not _slots(row, event, path, ("theme", "location"))):
        return world, {"path": path, "outcome": "DENIAL_NOT_LOCALLY_LICENSED"}
    # A denial from an ambiguous bare description must not affect all of
    # its possible antecedents. Bind the subject in this same world only.
    bound, reasons = _bind(event, path, frame, world, row, turn, surface, correction=True)
    if not {"theme", "location"} <= set(bound):
        return world, {"path": path, "outcome": "DENIAL_TARGET_NOT_ANCHORED", "bindings": reasons}
    subject, value = bound["theme"], bound["location"]
    claim = Claim(LOCATION, subject.identity, value.identity, _time(surface, event), frame.key,
                  turn, candidate, tuple(sorted(set(row["evidence"]))),
                  tuple(sorted({m.introduced_at for m in (subject, value) if m.introduced_at != turn})),
                  polarity="negative")
    mentions = {m.identity: m for m in world.mentions}
    mentions.update((m.identity, m) for m in (subject, value))
    return replace(world, claims=(*world.claims, claim), mentions=tuple(mentions.values())), {
        "path": path, "outcome": "RECORDED_DENIAL", "claim": asdict(claim), "bindings": reasons
    }


def _locate(world, subject, *, max_depth=8):
    path, evidence, visited = [], [], {subject}
    for _ in range(max_depth + 1):
        edges = [c for c in world.claims if c.slot == (LOCATION, subject, "") and c.polarity == "positive"]
        targets = {c.value for c in edges}
        if not targets:
            return tuple(path), tuple(evidence), "END"
        denials = [c for c in world.claims if c.slot == (LOCATION, subject, "")
                   and c.polarity == "negative" and c.value in targets]
        if len(targets) != 1 or denials:
            return tuple(sorted(targets)), tuple(evidence + edges + denials), "CONFLICT"
        target, = targets
        if target in visited or len(path) == max_depth:
            return (), tuple(evidence + edges), "CYCLE_OR_DEPTH_LIMIT"
        path.append(target)
        evidence.extend(edges)
        visited.add(target)
        subject = target
    raise AssertionError("unreachable")


def _query(frame, graph, row, surface):
    args = graph.get("args", ())
    if graph.get("operator") != "question" or len(args) != 1 or not (
            any(w in surface for w in WH_WORDS) or surface.rstrip("。!！").endswith(("？", "吗", "么"))):
        return None
    event = args[0]
    if event.get("kind") != "event" or frame is None or not _attested(row, frame):
        return None
    pattern = event.get("roles", {})
    variables = tuple(k for k, val in pattern.items() if val.get("kind") == "variable"
                      and not val.get("quantified") and val.get("name") in WH_WORDS)
    if any(node.get("name") in WH_WORDS for node in pattern.values() if node.get("kind") == "entity"):
        return None
    if not pattern or not _slots(row, event, ("args", 0), pattern):
        return None
    return event, variables


def _answer_from(world, frame, event, variables, time):
    bound = {}
    for role, node in event["roles"].items():
        if role not in variables:
            mention, _ = _resolve(world, node, accepted_reference=True)
            if mention is None:
                return (), (), "NO_ANCHORED_REFERENT"
            bound[role] = mention.identity
    names = {r.identity: r.name for r in world.mentions}
    if frame.effect == "located" and bound.get("theme") and variables == ("location",) and not time:
        ids, evidence, reason = _locate(world, bound["theme"])
        values = (tuple(names[i] for i in ids) if reason == "CONFLICT"
                  else ("，进而在".join(names[i] for i in ids),) if ids else ())
        return values, tuple(asdict(c) for c in evidence), reason
    values, evidence = set(), []
    for assertion in world.assertions:
        if assertion.predicate != frame.key or assertion.time != time:
            continue
        observed = dict(assertion.roles)
        if frame.effect == "located" and any(
            c.relation == LOCATION and c.polarity == "negative" and c.time == time
            and c.subject == observed.get("theme") and c.value == observed.get("location")
            for c in world.claims
        ):
            continue
        if any(observed.get(k) != v for k, v in bound.items()) or any(v not in observed for v in variables):
            continue
        values.add("、".join(names[observed[v]] for v in variables) if variables else "是")
        evidence.append(asdict(assertion))
    return tuple(sorted(values)), tuple(evidence), "EXPLICIT_EVENT_PROJECTION"


class GradedSession:
    """A bounded hypothesis ledger over real solver interpretations.

    Assumptions and projected relations remain inside each alternative. Undo
    rebuilds on the retained raw utterances, so dependent references are
    revalidated under their restored or retracted antecedents.
    """

    def __init__(self, engine, route="joint", budget=2048, *, cap=12, max_alternatives=6, margin=1.0):
        if cap < 1 or max_alternatives < 1 or margin < 0:
            raise ValueError("invalid memory search bounds")
        self.engine, self.route, self.budget = engine, route, budget
        self.cap, self.max_alternatives, self.margin = cap, max_alternatives, margin
        self._history = []
        self._retracted = set()
        self.worlds = (World(),)
        self.revision = 0
        self.limited = False

    @property
    def history(self):
        return tuple(self._history)

    def _context(self):
        inventories = []
        for world in self.worlds:
            inventories.append({m.identity: m for m in world.mentions})
        common = [item for identity, item in inventories[0].items()
                  if all(rows.get(identity) == item for rows in inventories[1:])]
        # Only a shared, unique typed referent can seed the ordinary parser.
        # Recency alone does not resolve competing people or things.
        context = {}
        for key, person in (("people", True), ("things", False)):
            matches = [item for item in common
                       if is_a(json.loads(item.node).get("type"), "person") == person]
            if len(matches) == 1:
                item, = matches
                context[key] = [{**json.loads(item.node), "referent_id": item.identity}]
        return context

    def _candidates(self, result):
        rows = [r for r in result.get("interpretations", ())
                if isinstance(r.get("graph"), dict) and not r.get("hard_rejected")
                and not r.get("hard_rejections") and isfinite(_score(r))]
        # Observe actual ordered interpretations but use a score window rather
        # than treating every weak mode in the retained parser forest as a fact.
        threshold = max((_score(row) for row in rows), default=0.0) - self.margin
        active = [row for row in rows if _score(row) >= threshold]
        return active[:self.max_alternatives], len(rows) - min(len(active), self.max_alternatives)

    def _update(self, rows, record, surface):
        expanded, notes = [], []
        clean = surface.rstrip("。！？!")
        explicit_repair = correction_prefix(clean, 0, len(clean)) is not None
        for world in self.worlds:
            pending, repairs = [], []
            for row in rows:
                candidate = row.get("candidate_id") or _key(row["graph"])
                # The current world owns every predecessor relation used here.
                branch = replace(world, choices=(*world.choices, f"{record.identity}:{candidate}"),
                                 score=world.score + _score(row))
                outcomes = []
                if not (surface.rstrip("。!！").endswith(("？", "吗", "么")) or surface.startswith(SCOPE_HEADS)):
                    for event, span, path, assertion_kind in _parts(row["graph"], surface, row):
                        correction = assertion_kind == "correction"
                        if explicit_repair and not correction:
                            continue
                        frame = self.engine.frame_contract(event.get("predicate"))
                        if frame is None:
                            continue
                        if assertion_kind == "denial":
                            branch, note = _append_denial(branch, frame, event, span, path, row,
                                                          record.identity, candidate)
                        else:
                            branch, note = _append_assertion(branch, frame, event, span, path, correction,
                                                             row, record.identity, candidate)
                        outcomes.append(note)
                receipt = {"world": world.choices, "candidate": candidate, "asserted_paths": outcomes}
                pending.append((branch, receipt))
                if any(attempt.get("retracted_claims") for attempt in outcomes):
                    repairs.append(branch)
            if explicit_repair and repairs:
                expanded.extend(repairs)
                for branch, receipt in pending:
                    if branch not in repairs:
                        receipt["outcome"] = "INAPPLICABLE_ALTERNATIVE_FOR_THIS_REPAIR_WORLD"
            else:
                expanded.extend(branch for branch, _ in pending)
            notes.extend(receipt for _, receipt in pending)
        if not expanded:
            return notes, 0, False
        expanded.sort(key=lambda world: (-world.score, world.choices))
        # Preserve distinct support/role identities. Identical absence of a
        # projection can be represented together for the current memory view.
        unique = {}
        for branch in expanded:
            key = self._state_key(branch)
            unique.setdefault(key, branch)
        kept = tuple(unique.values())[:self.cap]
        old_state = {self._state_key(w) for w in self.worlds}
        changed = {self._state_key(w) for w in kept} != old_state
        self.worlds = kept
        return notes, len(unique) - len(kept), changed

    @staticmethod
    def _state_key(world):
        # Keep authoritative utterance links while grouping alternate
        # derivations whose actual memory consequences are identical.
        claims = frozenset((c.slot, c.value, c.assertion, c.turn, c.polarity) for c in world.claims)
        events = frozenset((a.predicate, a.roles, a.time, a.turn) for a in world.assertions)
        return claims, events, frozenset(world.mentions)

    def _query_worlds(self, rows, surface):
        observations = []
        is_question = surface.rstrip("。!！").endswith(("？", "吗", "么")) or any(
            w in surface for w in WH_WORDS)
        queries = 0
        for row in rows:
            graph = row["graph"]
            if graph.get("operator") != "question":
                continue
            is_question = True
            args = graph.get("args", ())
            frame = self.engine.frame_contract(args[0].get("predicate")) if len(args) == 1 else None
            query = _query(frame, graph, row, surface)
            if not query:
                continue
            queries += 1
            event, variables = query
            time = _time(surface, event)
            for world in self.worlds:
                values, support, reason = _answer_from(world, frame, event, variables, time)
                observations.append({"world": world.choices, "query_candidate": row.get("candidate_id"),
                                     "values": values, "support": support, "reason": reason,
                                     "score": world.score + _score(row)})
        values = sorted({value for item in observations for value in item["values"]})
        maximal, prefix = values, []
        if values and all(o["reason"] == "END" for o in observations if o["values"]):
            # A branch stopping at a known container supplies a weaker
            # location path. It does not contradict another branch that
            # can extend that very path with an additional attested link.
            paths = {tuple(value.split("，进而在")) for value in values}
            maximal = ["，进而在".join(p) for p in sorted(paths)
                       if not any(p == q[:len(p)] and len(p) < len(q) for q in paths)]
            for elements in zip(*sorted(paths)):
                if len(set(elements)) != 1:
                    break
                prefix.append(elements[0])
        if len(maximal) > 1 or any(o["reason"] == "CONFLICT" for o in observations):
            status = "AMBIGUOUS"
        elif not values:
            status = "UNKNOWN" if is_question else "NO_QUERY"
        elif len(values) == 1 and all(item["values"] for item in observations) and queries == len(rows):
            status = "OBSERVED_CONSENSUS"
        else:
            status = "PREFERRED_CONDITIONAL"
        answer = maximal[0] if len(maximal) == 1 and status != "AMBIGUOUS" else None
        return {"status": status, "value": answer, "alternatives": values, "hypotheses": observations,
                "common_location_prefix": prefix,
                "verified_world_write": False, "external_action": False}

    def _turn(self, record, trace):
        context = self._context()
        result = self.engine.parse(record.text, self.route, self.budget, context, trace)
        surface = _surface(record.text)
        rows, omitted = self._candidates(result)
        before = self.revision
        query = self._query_worlds(rows, surface)
        updates, dropped, changed = ([], 0, False) if query["status"] != "NO_QUERY" else self._update(rows, record, surface)
        self.limited |= bool(result.get("decision", {}).get("search_limited") or omitted or dropped)
        self.revision += changed
        query["search_limited"] = self.limited
        result["answer"] = query["value"]
        result["state"] = {
            "revision_before": before, "revision_after": self.revision, "worlds": len(self.worlds),
            "commitment": AUTHORITY if changed else "unchanged", "answer_status": query["status"],
            "verified_world_write": False, "external_action": False
        }
        result.setdefault("trace", {})["memory"] = {
            "turn": record.identity, "question": query, "assertion_attempts": updates,
            "candidate_omissions": omitted, "world_omissions": dropped,
            "shared_context_keys": sorted(context), "history_length": len(self._history),
        }
        return result

    def turn(self, text, trace=False):
        if not isinstance(text, str):
            raise TypeError("raw utterance must be text")
        record = RawTurn(f"turn-{len(self._history) + 1:06d}", text)
        result = self._turn(record, trace)
        self._history.append(record)
        result["trace"]["memory"]["history_length"] = len(self._history)
        return result

    def _change_activation(self, identity, *, active):
        if identity not in {t.identity for t in self._history}:
            raise KeyError(identity)
        if (identity not in self._retracted) == active:
            return self.revision
        old_worlds, old_limit, old_revision = self.worlds, self.limited, self.revision
        next_retracted = self._retracted - {identity} if active else self._retracted | {identity}
        self.worlds, self.limited = (World(),), False
        try:
            for original in self._history:
                if original.identity not in next_retracted:
                    self._turn(original, False)
        except Exception:
            self.worlds, self.limited, self.revision = old_worlds, old_limit, old_revision
            raise
        self._retracted = next_retracted
        self.revision = old_revision + 1
        return self.revision

    def retract(self, turn_id):
        return self._change_activation(turn_id, active=False)

    def restore(self, turn_id):
        return self._change_activation(turn_id, active=True)
