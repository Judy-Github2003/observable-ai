"""Closed Def interface for typed Grammar Class composition. Codex, 2026-12-01."""

from copy import deepcopy


def bound_roles(value):
    return value.get("roles", {})


class SemanticDefs:
    """Each Def consumes daughter semantic values and emits an inert semantic value."""

    def __init__(self, reject):
        self.reject = reject

    def require(self, condition, reason):
        if not condition:
            raise self.reject(reason)

    def role(self, name, nominal, predicate=None):
        if nominal is None:
            return
        if nominal.get("members"):
            for member in nominal["members"]:
                self.role(name, member, predicate)
            return
        entity_type = nominal.get("entity_type")
        if name == "location":
            allowed = {"location"}
        elif name in {"theme", "stimulus"}:
            allowed = {"thing"}
            if predicate in {"喜欢", "看", "看见", "找"}:
                allowed |= {"person", "location", "organization"}
            if predicate in {"吃", "喝", "读", "阅读", "读完"} and nominal.get("entity_class") != "pronoun":
                classes = {"吃": {"fruit", "thing"}, "喝": {"liquid"},
                           "读": {"book", "sheet", "thing"}, "阅读": {"book", "sheet", "thing"},
                           "读完": {"book", "sheet", "thing"}}[predicate]
                self.require(nominal.get("entity_class") in classes, f"selection:{predicate}:{name}")
        else:
            allowed = {"person"}
        self.require(entity_type in allowed, f"type:{name}:{entity_type}")

    def event(self, parts, predicate, obj=None, subject=None, extra=None, asp=None,
              omitted=False, suppressed=False, transitive=True):
        frame = parts[predicate]
        key = frame["predicate"]
        sr = frame["subject_role"]
        roles = {sr: parts[subject] if subject is not None else None}
        if transitive:
            obj_role = frame["object_role"]
            self.require(obj is not None or omitted, "missing_frame_object")
            roles[obj_role] = parts[obj] if obj is not None else None
        if frame["extra_role"]:
            self.require(extra is not None, "missing_frame_extra_argument")
            roles[frame["extra_role"]] = parts[extra]
        for name, value in roles.items():
            self.role(name, value, key)
        return {"kind": "EVENT", "predicate": key, "roles": roles, "subject_role": sr,
                "object_role": frame["object_role"] if transitive else None,
                "aspect": parts[asp]["aspect"] if asp is not None else None,
                "predicate_class_id": frame["class_id"], "predicate_span": frame["span"],
                "suppressed_roles": [sr] if suppressed else []}

    def with_subject(self, body, actor):
        body = deepcopy(body)
        if body["kind"] == "EVENT":
            name = body["subject_role"]
            self.require(name and body["roles"][name] is None, "subject_already_bound")
            self.role(name, actor, body["predicate"])
            body["roles"][name] = actor
        elif body["kind"] in {"OPERATOR", "TEMPORAL"}:
            body["body"] = self.with_subject(body["body"], actor)
        elif body["kind"] == "DISCOURSE" and body.get("shared_subject"):
            for side in ("left", "right"):
                body[side] = self.with_subject(body[side], actor)
        else:
            raise self.reject("construction_cannot_take_subject")
        return body

    def bind(self, parts):
        return self.with_subject(parts[1], parts[0])

    def quantity(self, parts):
        num, classifier, value = parts
        self.require(value["classifier"] is None and not value.get("members"), "quantity_already_bound")
        actual = value["entity_class"]
        if value.get("reference") == "pronoun" or actual not in classifier["allowed"]:
            raise self.reject(f"classifier:{classifier['surface']}:{actual}")
        return {**value, "quantity": num["value"], "classifier": classifier["surface"]}

    def modify(self, parts, nominal):
        adj, value = parts[0], parts[nominal]
        self.require(value["entity_type"] in {"person", "thing"}, "modifier_requires_concrete_entity")
        self.require(not value.get("members"), "coordinate_modifier_attachment")
        self.require(value["quantity"] is None, "modifier_outside_quantified_nominal")
        entry = {key: adj[key] for key in ("surface", "feature", "value", "span")}
        return {**value, "modifiers": [entry, *value["modifiers"]]}

    def relative(self, parts):
        actor, frame, aspect, _, head = parts
        embedded = self.event((actor, frame, aspect, head), 1, subject=0, asp=2, obj=3)
        return {**head, "relative": embedded}

    def join(self, parts):
        left, _, right = parts
        self.require(left["entity_type"] == right["entity_type"], "coordinate_entity_types")
        self.require(not left.get("members"), "coordination_right_associative")
        return {**left, "members": [left, *right.get("members", [right])],
                "id": None, "reference": "coordination", "quantity": None, "classifier": None, "modifiers": []}

    def nominal_location(self, parts):
        head, _, place = parts
        self.role("location", place)
        return {**head, "location": place}

    def repeat(self, parts, last):
        first, final = parts[0], parts[last]
        surface = first.get("spelling", first.get("surface"))
        self.require(surface == final.get("spelling", final.get("surface")), "nonidentical_reduplication")
        self.require(last != 2 or parts[1]["value"] == 1, "reduplication_requires_one")
        self.require(len(surface) == 1, "productive_reduplication_monosyllable_required")
        return {"kind": "MORPHOLOGY", "strategy": "REDUPLICATION", "lemma": surface,
                "surface": surface + ("一" if last == 2 else "") + surface,
                "frame": first if "predicate" in first else None}

    def repeat_action(self, parts):
        repeat, obj = parts
        self.require(repeat["frame"] is not None, "not_verbal_reduplication")
        return {**self.event((repeat["frame"], obj), 0, obj=1), "morphology": "REDUPLICATION"}

    def relation(self, parts, relation):
        left, _, right = parts[:3]
        if relation == "AT":
            self.role("location", right)
            self.require(left["entity_type"] != "organization", "location_left_not_physical")
            roles = {"entity": left, "location": right}
        elif relation == "EXISTS":
            self.role("location", left)
            roles = {"location": left, "entity": right}
        else:
            self.require(left["entity_type"] == right["entity_type"], "comparison_requires_compatible_entities")
            roles = {"subject": left, "standard": right, "attribute": parts[3]["surface"]}
        return {"kind": "RELATION", "relation": relation, "roles": roles}

    def prefix(self, parts):
        return {"kind": "OPERATOR", "operator": parts[0]["operator"], "body": parts[1]}

    def connect(self, parts, relation, left, right):
        return {"kind": "DISCOURSE", "relation": relation, "left": parts[left], "right": parts[right]}

    def marked_connect(self, parts, comma=True):
        anchor = 3 if comma else 2
        return {"kind": "DISCOURSE", "relation": "CONDITION", "left": parts[1],
                "right": self.with_subject(parts[anchor + 2], parts[anchor])}

    def shared_sequence(self, parts, second):
        return {"kind": "DISCOURSE", "relation": "SEQUENCE",
                "left": self.with_subject(parts[2], parts[0]),
                "right": self.with_subject(parts[second], parts[0])}

    def quote(self, parts, marker=None):
        scope = {"kind": "QUOTE", "scope": "REPORT_ONLY", "body": parts[1]}
        if marker is not None and parts[marker]["surface"] in {"？", "?"}:
            scope["quoted_speech_act"] = "QUESTION"
        return scope

    def purpose_control(self, parts):
        matrix = parts[3]
        self.require(matrix["kind"] == "EVENT", "purpose_requires_control_matrix")
        controller = matrix["roles"].get(matrix["subject_role"])
        self.require(controller is not None, "purpose_missing_controller")
        return {"kind": "DISCOURSE", "relation": "PURPOSE", "left": matrix,
                "right": self.with_subject(parts[1], controller)}

    def temporal(self, parts):
        return {"kind": "TEMPORAL", "time": parts[0]["surface"], "body": parts[1]}

    def resultative(self, parts, predicate, result, obj, asp, subject=None):
        base, outcome = parts[predicate]["predicate"], parts[result]["surface"]
        allowed = {"完": {"吃", "喝", "读", "阅读", "看", "写"}, "干净": {"擦", "洗", "扫"},
                   "起来": {"拿", "捡", "搬"}, "下来": {"拿", "搬", "取"}}
        self.require(base in allowed[outcome], "incompatible_resultative")
        value = self.event(parts, predicate, obj=obj, asp=asp, subject=subject)
        return {**value, "result": outcome, "result_span": parts[result]["span"]}

    def question(self, parts, query_role):
        first, operator, third = parts
        if query_role == "location":
            self.require(third["surface"] in {"哪里", "哪儿"}, "wh_location_requires_locative")
            return {"kind": "QUESTION", "operator": "WH", "query_role": "location",
                    "body": {"kind": "RELATION", "relation": "AT", "roles": {"entity": first, "location": None}}}
        wh = first if query_role == "subject" else third
        role = operator["subject_role"] if query_role == "subject" else operator["object_role"]
        if query_role == "subject":
            self.require(wh["surface"] == "谁", "wh_subject_requires_person")
            event = self.event(parts, 1, obj=2)
        else:
            self.require(wh["surface"] in {"谁", "什么"}, "wh_object_type_mismatch")
            if wh["surface"] == "谁":
                self.role(role, {"entity_type": "person", "entity_class": "person"}, operator["predicate"])
            event = self.event(parts, 1, subject=0, omitted=True)
        return {"kind": "QUESTION", "operator": "WH", "query_role": role, "body": event}

    def attitude(self, parts, body_index=2):
        holder, attitude = parts[:2]
        content = parts[body_index]
        self.role("actor", holder)
        return {"kind": "ATTITUDE", "predicate": attitude["predicate"], "holder": holder,
                "factivity": attitude["factivity"], "content": content}

    def motion(self, parts):
        marker, location = parts
        self.role("location", location)
        return {"kind": "EVENT", "predicate": marker["surface"], "roles": {"actor": None, "location": location},
                "subject_role": "actor", "object_role": None, "aspect": None,
                "suppressed_roles": [], "predicate_span": marker["span"]}

    def serial(self, parts):
        return {"kind": "DISCOURSE", "relation": "SEQUENCE", "left": self.motion(parts[:2]), "right": parts[2],
                "shared_subject": True}

    def pivotal(self, parts):
        requester, marker, addressee, vp = parts
        self.role("actor", requester)
        self.role("recipient", addressee)
        return {"kind": "REQUEST", "predicate": marker["surface"],
                "roles": {"requester": requester, "addressee": addressee},
                "content": self.with_subject(vp, addressee)}

    def topic(self, parts):
        item, _, actor, vp = parts
        self.require(vp["kind"] == "EVENT", "topic_requires_open_event_object")
        event = self.with_subject(vp, actor)
        name = event["object_role"]
        self.require(name and event["roles"][name] is None, "topic_object_already_bound")
        self.role(name, item, event["predicate"])
        event["roles"][name] = item
        return event

    def repair(self, parts, index, rejected=None):
        return {"kind": "REPAIR", "replacement": parts[index],
                "rejected": None if rejected is None else parts[rejected]}

    def clarify(self, parts):
        return {"kind": "CLARIFICATION", "replacement": parts[1]}

    def request(self, parts):
        return {"kind": "REQUEST", "predicate": parts[0]["surface"],
                "roles": {}, "content": parts[1]}


def compile_grammar(chart, entries):
    defs = SemanticDefs(chart.Reject)
    rules = []
    for entry in entries:
        operation, params, lhs = getattr(defs, entry["operation"]), entry["params"], entry["lhs"]

        def compose(children, operation=operation, params=params, lhs=lhs):
            return chart.Value(lhs, operation(tuple(child.data for child in children), **params))

        priority = -2 if entry["operation"] == "nominal_location" else 0
        typed_slots = {
            "quantity": {2: ("$head_type", "Head")}, "modify": {params.get("nominal"): ("$head_type", "Head")},
            "relative": {0: ("person", "EmbeddedSubject"), 4: ("$head_type", "Head")},
            "join": {0: ("$head_type", "CoordHead"), 2: ("$head_type", "CoordTail")},
            "nominal_location": {0: ("$head_type", "Head"), 2: ("location", "Location")},
            "attitude": {0: ("person", "Holder")},
            "pivotal": {0: ("person", "Requester"), 2: ("person", "Addressee")},
            "serial": {1: ("location", "Destination")}, "motion": {1: ("location", "Destination")},
        }.get(entry["operation"], {})
        if entry["operation"] == "relation":
            typed_slots = {"AT": {2: ("location", "Location")}, "EXISTS": {0: ("location", "Location")},
                           "COMPARE": {0: ("$comparison_type", "Subject"), 2: ("$comparison_type", "Standard")}}[params["relation"]]
        slots = []
        for index, category in enumerate(entry["slots"]):
            if index in typed_slots:
                feature, slot_role = typed_slots[index]
                slots.append(chart.Slot(category, (("entity_type", feature),), slot_role))
            else:
                slots.append(chart.Slot(category))
        output = (("entity_type", "$head_type"),) if lhs == "NP" else ()
        rules.append(chart.Rule(entry["grammar_id"], lhs, tuple(slots), compose, source=tuple(entry["evidence_ids"]),
                                priority=priority, output_features=output, scope="research-dialogue",
                                effects=("READ_ONLY",), bindings=False))
    return chart.compile_rules(rules)

