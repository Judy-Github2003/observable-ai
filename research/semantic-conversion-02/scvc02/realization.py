"""Codex, 2026-12-02: Mandarin realization and SCVC02 scope distinctions."""

from dataclasses import dataclass

from .composition import open_slots, realizable_quantifier
from .source_frames import FRAME_MAPS
from .teacher import FRAMES_BY_KEY, FUNCTIONS, Frame, is_a


REALIZATION = "OA:SCV2:DEF:REALIZE:"
_RENDER_FRAMES = {**FRAMES_BY_KEY, **{
    item.key: Frame(item.key, (item.cue,), item.roles, (item.identity,)) for item in FRAME_MAPS
}}
_CANONICAL_MODIFIER = {
    canonical: aliases.split()[0] for aliases, canonical in FUNCTIONS["ADJ"].items()
}
_ASPECT = {
    "perfective": "了", "experiential": "过", "durative": "着",
    "completed": "了", "了": "了", "过": "过", "着": "着",
}
_DETERMINERS = {
    "proximal": "这", "distal": "那", "universal": "每", "all": "所有",
    "existential": "一些", "free_choice": "任何", "previously_specified": "该",
    "none": "没有任何",
}
_SURFACE_DETERMINERS = {
    "这": "proximal", "这个": "proximal", "那": "distal", "那个": "distal",
    "这些": "proximal_plural", "那些": "distal_plural",
    "每": "universal", "每个": "universal", "所有": "all",
    "有些": "existential", "一些": "existential",
}
_DETERMINERS.update({"proximal_plural": "这些", "distal_plural": "那些"})
_VARIABLES = {
    "person": "谁", "social": "哪个主体", "location": "哪里", "time": "什么时候",
    "quantity": "多少", "count": "多少", "cause": "为什么", "manner": "怎么",
}
_ROLE_PREP = {
    "source": "从", "beneficiary": "为", "instrument": "用", "companion": "和",
    "destination": "到", "location": "在", "standard": "与", "pledgee": "向",
}
_PREFIX = {
    "negation": "不", "negative": "不", "not_actual": "没",
    "possible": "可能", "possibility": "可能", "hypothesis": "也许", "uncertain": "不一定",
    "necessary": "必须", "necessity": "必须", "ought": "应该", "certain": "一定",
    "prohibit": "不要", "progressive": "正在", "repeated_actual": "又",
    "repeated_projected": "再", "continuing": "仍然", "already": "已经",
    "imminent": "即将", "recent": "刚刚", "future": "将要",
    "able": "能够", "permission": "可以",
}
_BINARY = {
    "cause": ("因为", "，所以"),
    "contrast": ("虽然", "，但是"),
    "temporal_order": ("先", "，再"),
    "sequence": ("先", "，然后"),
    "elaboration": ("", "，也就是说，"),
    "correction": ("原先说的是", "；准确地说，"),
    "simultaneous": ("", "，同时"),
    "purpose": ("", "，以便"),
    "unless": ("除非", "，否则"),
    "otherwise": ("", "，否则"),
}
_CONDITIONAL = {
    "conditional": ("如果", "就"),
    "sufficient_condition": ("只要", "就"),
    "necessary_condition": ("只有", "才"),
    "concession": ("即使", "也"),
    "counterfactual": ("要不是", "就"),
}
_CL_BY_TYPE = (
    ("person", "位"), ("animal", "只"), ("book", "本"), ("ticket", "张"),
    ("paper", "张"), ("document", "份"), ("vehicle", "辆"), ("room", "间"),
    ("organization", "家"), ("plant", "棵"), ("clothing", "件"),
)
_RELATED = {
    "located": ("theme", "location", "在"),
    "possess": ("holder", "theme", "有"),
    "contains": ("container", "theme", "包含"),
    "is-a": ("theme", "class", "是"),
    "belongs-to": ("theme", "holder", "属于"),
}


@dataclass(frozen=True, slots=True)
class Realization:
    text: str | None
    status: str
    operations: tuple[str, ...]
    reason: str | None = None


class _Unsupported(ValueError):
    pass


def classifier(node):
    explicit = node.get("classifier")
    if explicit:
        return explicit
    semantic_type = node.get("type", "")
    for classifier_type, word in _CL_BY_TYPE:
        if is_a(semantic_type, classifier_type):
            return word
    return "个"


def _number(quantity, following_classifier):
    if type(quantity) is not int or quantity < 0:
        raise _Unsupported("unsupported_quantity")
    if quantity == 2 and following_classifier:
        return "两"
    if quantity < 10:
        return "零一二三四五六七八九"[quantity]
    if quantity < 100:
        tens, ones = divmod(quantity, 10)
        return ("" if tens == 1 else _number(tens, False)) + "十" + (_number(ones, False) if ones else "")
    return str(quantity)


def _modifiers(items):
    output = []
    for modifier in items or ():
        if isinstance(modifier, str):
            output.append(_CANONICAL_MODIFIER.get(modifier, modifier))
        elif isinstance(modifier, dict) and (modifier.get("value") or modifier.get("name")):
            word = modifier.get("value", modifier.get("name"))
            output.append(_CANONICAL_MODIFIER.get(word, word))
        else:
            raise _Unsupported("unsupported_modifier")
    if not output:
        return ""
    joined = "".join(output)
    return joined + ("的" if len(joined) > 1 and not joined.endswith("的") else "")


class _Renderer:
    def __init__(self, style):
        self.style = style
        self.steps = []

    def note(self, operation):
        self.steps.append(REALIZATION + operation)

    def render(self, node, depth=0, prefix="", embedded=False):
        if not isinstance(node, dict) or depth > 32:
            raise _Unsupported("malformed_graph_or_depth")
        kind = node.get("kind")
        if kind == "entity":
            result = self.entity(node, depth)
        elif kind == "variable":
            self.note("bind-variable-surface")
            result = _VARIABLES.get(node.get("type"), "什么")
        elif kind == "event":
            return self.event(node, depth, prefix, embedded)
        elif kind == "operator":
            return self.operator(node, depth, prefix)
        elif kind == "relation":
            return self.relation(node, depth, prefix)
        elif kind == "document":
            segments = node.get("segments", [])
            if prefix or not segments or not all(item.get("status") == "RESOLVED" for item in segments):
                raise _Unsupported("document_has_unresolved_segments")
            self.note("document-preserve-segment-order")
            clauses = (self.render(item["graph"], depth + 1, embedded=True) for item in segments)
            return "".join(clause if clause.endswith(("。", "？", "！")) else clause + "。" for clause in clauses)
        elif kind == "answer" and isinstance(node.get("value"), dict):
            self.note("project-answer")
            result = self.render(node["value"], depth + 1, embedded=True)
        else:
            raise _Unsupported(f"unsupported_kind:{kind}")
        if prefix:
            raise _Unsupported("operator_requires_proposition")
        return result

    def entity(self, node, depth):
        name = node.get("name")
        if not isinstance(name, str) or not name.strip():
            raise _Unsupported("entity_missing_name")
        if name in {"SPEAKER", "ADDRESSEE", "SPEAKER_GROUP", "ADDRESSEE_GROUP"}:
            self.note("indexical-person")
            name = {"SPEAKER": "我", "ADDRESSEE": "你", "SPEAKER_GROUP": "我们", "ADDRESSEE_GROUP": "你们"}[name]
        head = _modifiers(node.get("modifiers")) + name
        if relative := node.get("relative"):
            head = self.relative(node, relative, depth) + "的" + head
        owner, attributed_to = node.get("owner"), node.get("attributed_to")
        if owner and attributed_to and owner != attributed_to:
            raise _Unsupported("conflicting_nominal_attribution")
        if owner := (owner or attributed_to):
            self.note("possessive-description")
            head = self.render(owner, depth + 1, embedded=True) + "的" + head
        if region := node.get("region"):
            marker = {
                "inside": "里", "outside": "外", "above": "上", "below": "下",
                "front": "前", "behind": "后", "beside": "旁边", "near": "附近",
            }.get(region)
            if marker is None:
                raise _Unsupported("unknown_region")
            self.note("spatial-description")
            head += marker
        determiner = node.get("determiner")
        determiner = _SURFACE_DETERMINERS.get(determiner, determiner)
        if determiner and determiner not in _DETERMINERS:
            raise _Unsupported("unknown_determiner")
        det = _DETERMINERS.get(determiner, "")
        quantity = node.get("quantity")
        if quantity is not None:
            if det and determiner not in {"proximal", "distal"}:
                raise _Unsupported("potentially_conflicting_quantification")
            self.note("numeral-classifier-head")
            return det + _number(quantity, True) + classifier(node) + head
        if determiner in {"proximal", "distal", "universal"}:
            self.note("deictic-or-distributive-classifier")
            return det + classifier(node) + head
        self.note("nominal-description")
        return det + head

    def relative(self, head, relative, depth):
        if not isinstance(relative, dict):
            raise _Unsupported("malformed_relative_clause")
        predicate = relative.get("predicate")
        frame = _RENDER_FRAMES.get(predicate) if isinstance(predicate, str) else None
        roles = relative.get("roles")
        gap = relative.get("head_role")
        if body := relative.get("scoped_body"):
            openings = open_slots(body)
            if len(openings) != 1 or openings[0].role != gap or openings[0].predicate != predicate:
                raise _Unsupported("scoped_relative_gap_not_licensed")
            pre = ""
            for index in openings[0].path:
                name = body.get("operator")
                if name not in _PREFIX:
                    raise _Unsupported("unsupported_relative_scope")
                pre += _PREFIX[name]
                body = body["args"][index]
            if frame is None or frame.binding_issue({**body["roles"], gap: head}):
                raise _Unsupported("scoped_relative_type_conflict")
            self.note("relative-scoped-gap")
            return self.event(body, depth + 1, pre, True, gap=gap)
        if frame is None or not isinstance(roles, dict) or not isinstance(gap, str):
            raise _Unsupported("relative_contract_unavailable")
        if gap in roles or gap not in {role.name for role in frame.roles[:2]}:
            raise _Unsupported("relative_gap_not_licensed")
        issue = frame.binding_issue({**roles, gap: head})
        if issue:
            raise _Unsupported(issue)
        self.note("relative-head-gap")
        return self.event({"predicate": predicate, "roles": roles, "aspect": relative.get("aspect"),
                           "adverbial": relative.get("adverbial")},
                          depth + 1, "", True, gap=gap)

    def event(self, node, depth, prefix, embedded, gap=None):
        predicate = node.get("predicate")
        frame = _RENDER_FRAMES.get(predicate) if isinstance(predicate, str) else None
        roles = node.get("roles")
        if not frame or not isinstance(roles, dict):
            raise _Unsupported(f"unavailable_frame:{predicate}")
        # A transmitted event may already have a verified local role graph. Never
        # drop a bound role or insert a guessed argument merely to fill wording.
        issue = None if gap is not None else frame.binding_issue(roles)
        if issue:
            raise _Unsupported(issue)
        if predicate in {"cause-action", "invite-to"} and gap is None:
            recipient, content = roles["recipient"], roles["content"]
            inner_prefix = ""
            while content.get("kind") == "operator" and content.get("operator") in _PREFIX and len(content.get("args", ())) == 1:
                inner_prefix += _PREFIX[content["operator"]]
                content = content["args"][0]
            content_roles = content.get("roles", {})
            controllers = [role for role in ("agent", "experiencer") if content_roles.get(role) == recipient]
            if content.get("kind") == "event" and len(controllers) == 1:
                controller = controllers[0]
                body = {**content, "roles": {role: value for role, value in content_roles.items()
                                              if role != controller}}
                self.note("pivotal-shared-controller")
                return (self.render(roles["agent"], depth + 1, embedded=True) + prefix + frame.forms[0]
                        + self.render(recipient, depth + 1, embedded=True)
                        + self.event(body, depth + 1, inner_prefix, True, gap=controller))
        bound = [(role.name, roles[role.name]) for role in frame.roles if roles.get(role.name) is not None]
        words = [(role, self.render(value, depth + 1, embedded=True)) for role, value in bound]
        skipped_subject = bool(frame.roles and gap == frame.roles[0].name)
        subject = "" if skipped_subject or not words else words[0][1]
        middle = words if skipped_subject else words[1:]
        aspect = node.get("aspect")
        if aspect is not None and str(aspect).lower() not in _ASPECT:
            raise _Unsupported(f"unsupported_aspect:{aspect}")
        suffix = _ASPECT.get(str(aspect).lower(), "")
        if suffix == "了" and "没" in prefix:
            raise _Unsupported("perfective_and_negative_actual_scope_requires_explicit_paraphrase")
        verb = frame.forms[0]
        if adverbial := node.get("adverbial"):
            if not isinstance(adverbial, str) or any(mark in adverbial for mark in "。？！；，"):
                raise _Unsupported("invalid_lexical_adverbial")
            prefix += adverbial
            self.note("lexical-adverbial")
        if node.get("time") is not None:
            time = node["time"]
            if isinstance(time, str):
                prefix = time + prefix
            elif isinstance(time, dict):
                prefix = self.render(time, depth + 1, embedded=True) + prefix
            else:
                raise _Unsupported("unsupported_temporal_anchor")
            self.note("time-adjunct")
        if predicate in {"give", "gift", "lend", "return-item", "mail", "send-message", "tell"}:
            controlled_verb = {
                "give": "给", "gift": "送给", "lend": "借给", "return-item": "还给",
                "mail": "寄给", "send-message": "发给", "tell": "告诉",
            }
            by_role = dict(middle)
            recipient = by_role.get("recipient")
            theme = by_role.get("theme", by_role.get("content"))
            if recipient is not None and theme is not None:
                if predicate == "tell" or self.style in {"neutral", "active"}:
                    self.note("recipient-before-theme")
                    return subject + prefix + controlled_verb[predicate] + suffix + recipient + theme
                if self.style == "ba":
                    self.note("disposal-transfer")
                    disposition = "交给" if predicate == "give" else controlled_verb[predicate]
                    return subject + prefix + "把" + theme + disposition + suffix + recipient
                if self.style == "passive":
                    self.note("passive-transfer")
                    disposition = "交给" if predicate == "give" else controlled_verb[predicate]
                    return theme + prefix + "被" + subject + disposition + suffix + recipient
            if predicate == "return-item":
                verb = "归还"
            elif predicate == "mail":
                verb = "邮寄"
            elif predicate == "send-message":
                verb = "发送"
        if predicate == "place":
            by_role = dict(middle)
            location = by_role["location"]
            if gap == "theme":
                self.note("relative-location-gap")
                return subject + prefix + "放在" + suffix + location
            theme = by_role["theme"]
            if self.style == "passive":
                self.note("passive-location-result")
                return theme + prefix + "被" + subject + "放在" + suffix + location
            self.note("disposal-location-result")
            return subject + prefix + "把" + theme + "放在" + suffix + location
        if predicate in {"move-go", "come", "depart", "arrive", "enter", "exit", "return-travel", "pass", "located"}:
            self.note("lexical-motion-path")
            return subject + prefix + verb + suffix + "".join(value for _, value in middle)
        if len(middle) == 1 and middle[0][0] in {"theme", "stimulus"} and self.style == "passive":
            if predicate in {"like", "dislike", "is-a", "believe", "know", "want"}:
                raise _Unsupported("passive_disallowed_by_frame")
            self.note("theme-passive")
            return middle[0][1] + prefix + "被" + subject + verb + suffix
        if len(middle) == 1 and middle[0][0] == "theme" and self.style == "ba":
            if predicate not in {"remove", "pick-up", "wash", "repair", "break", "read", "write", "delete", "print"}:
                raise _Unsupported("disposal_requires_result_or_affected_theme")
            if not suffix and predicate not in {"remove", "pick-up", "break", "delete"}:
                raise _Unsupported("disposal_requires_explicit_completion")
            self.note("theme-disposal")
            return subject + prefix + "把" + middle[0][1] + verb + suffix
        if self.style in {"passive", "ba"}:
            raise _Unsupported(f"requested_voice_unlicensed:{predicate}")
        adjuncts, direct = [], []
        for role, phrase in middle:
            if role in _ROLE_PREP:
                adjuncts.append(_ROLE_PREP[role] + phrase)
            elif role == "recipient" and direct:
                adjuncts.append("向" + phrase)
            else:
                direct.append(phrase)
        if embedded and predicate in {"say", "state", "tell"} and len(direct) == 1:
            # The event itself remains an utterance. Quotation marking, if any,
            # belongs to its composed content node.
            self.note("reported-content-slot")
        self.note("frame-ordered-predicate")
        return subject + prefix + "".join(adjuncts) + verb + suffix + "".join(direct)

    def relation(self, node, depth, prefix):
        relation = str(node.get("relation") or node.get("predicate", "")).lower()
        roles = node.get("roles", {})
        if relation == "property":
            target = roles.get("entity", roles.get("theme"))
            value = roles.get("property", node.get("value"))
            if not isinstance(value, str):
                raise _Unsupported("property_needs_named_value")
            self.note("property-predication")
            return self.render(target, depth + 1, embedded=True) + prefix + _CANONICAL_MODIFIER.get(value, value)
        if relation not in _RELATED:
            raise _Unsupported(f"unsupported_relation:{relation}")
        left, right, verb = _RELATED[relation]
        if set(roles) != {left, right}:
            raise _Unsupported("relation_slots_do_not_match")
        self.note("relation-predication")
        return (self.render(roles[left], depth + 1, embedded=True) + prefix + verb
                + self.render(roles[right], depth + 1, embedded=True))

    def operator(self, node, depth, prefix):
        operation = node.get("operator", "")
        args = node.get("args")
        if not isinstance(args, (tuple, list)) or not args:
            raise _Unsupported("operator_missing_arguments")
        if operation in {"forall", "exists"}:
            dequantified = realizable_quantifier(node)
            if dequantified is None or dequantified is node:
                raise _Unsupported("quantifier_scope_cannot_be_preserved")
            self.note("quantifier-realization")
            return self.render(dequantified, depth + 1, prefix=prefix, embedded=True)
        if operation == "negation" and len(args) == 1 and args[0].get("operator") in {"forall", "exists"}:
            self.note("negation-over-quantifier")
            return prefix + "并不是" + self.render(args[0], depth + 1, embedded=True)
        if operation in _PREFIX and len(args) == 1:
            self.note("scope-" + operation)
            return self.render(args[0], depth + 1, prefix + _PREFIX[operation], embedded=True)
        if prefix:
            raise _Unsupported("scope_over_non_prefixable_construction")
        if operation in _CONDITIONAL and len(args) == 2:
            self.note("scope-" + operation)
            premise, consequence = _CONDITIONAL[operation]
            result = args[1]
            # The correlative may already have been observed next to the predicate.
            if result.get("adverbial") == consequence:
                result = {key: value for key, value in result.items() if key != "adverbial"}
            return (premise + self.render(args[0], depth + 1, embedded=True) + "，"
                    + self.render(result, depth + 1, prefix=consequence, embedded=True))
        if operation in _BINARY and len(args) == 2:
            self.note("scope-" + operation)
            before, middle = _BINARY[operation]
            return before + self.render(args[0], depth + 1, embedded=True) + middle + self.render(
                args[1], depth + 1, embedded=True
            )
        if operation in {"and", "or"} and len(args) >= 2:
            self.note("scope-" + operation)
            connector = "，并且" if operation == "and" else "，或者"
            return connector.join(self.render(arg, depth + 1, embedded=True) for arg in args)
        if operation == "correction" and len(args) == 1:
            self.note("explicit-correction")
            return "更正：" + self.render(args[0], depth + 1, embedded=True)
        if operation in {"quote", "reported"} and len(args) in {1, 2}:
            self.note("scope-" + operation)
            clause = self.render(args[-1], depth + 1, embedded=True)
            speaker = self.render(args[0], depth + 1, embedded=True) if len(args) == 2 else ""
            if operation == "quote":
                if not clause.endswith(("。", "？", "！")):
                    clause += "。"
                return (speaker + "说：" if speaker else "") + "“" + clause + "”"
            return speaker + "说" + clause if speaker else "据称" + clause
        if operation in {"question", "imperative"} and len(args) == 1:
            self.note("speech-act-" + operation)
            clause = self.render(args[0], depth + 1, embedded=True)
            if operation == "question":
                return clause + ("？" if _contains_variable(args[0]) else "吗？")
            return "请" + clause
        raise _Unsupported(f"unsupported_operator_or_arity:{operation}")


def _contains_variable(node, depth=0):
    if depth > 32:
        return False
    if isinstance(node, dict):
        return node.get("kind") == "variable" or any(
            _contains_variable(node[field], depth + 1)
            for field in ("roles", "args", "owner", "attributed_to", "value") if field in node
        ) or ("kind" not in node and any(_contains_variable(value, depth + 1) for value in node.values()))
    if isinstance(node, (tuple, list)):
        return any(_contains_variable(item, depth + 1) for item in node)
    return False


def realize_detailed(graph, style="neutral"):
    if style not in {"neutral", "active", "ba", "passive"}:
        return Realization(None, "UNSUPPORTED", (), "unknown_style")
    renderer = _Renderer(style)
    try:
        wording = renderer.render(graph)
    except _Unsupported as error:
        return Realization(None, "UNSUPPORTED", tuple(renderer.steps), str(error))
    stop = ("。", "？", "！", "。”", "？”", "！”")
    if graph.get("kind") in {"event", "relation", "operator"} and not wording.endswith(stop):
        wording += "。"
    return Realization(wording, "REALIZED", tuple(renderer.steps))


def realize(graph, style="neutral"):
    """Return explicit Mandarin, with failure available through realize_detailed."""
    return realize_detailed(graph, style).text
