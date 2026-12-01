"""Composable content operations on frozen SF01 semantic values. Codex, 2026-12-01."""

from copy import deepcopy
from datetime import date

from sfo.runtime_semantics import SemanticDefs as FoundationDefs


MOTION_PATHS = {
    "进": "ENTER", "出": "EXIT", "回": "RETURN", "到": "REACH",
    "过": "CROSS", "上": "ASCEND", "下": "DESCEND",
}


class SemanticDefs(FoundationDefs):
    """Every new operation is a pure, typed content transformation."""

    def concrete(self, item):
        return item.get("entity_type") in {"person", "thing", "location", "organization"}

    def with_subject(self, body, actor):
        if body["kind"] == "RELATION" and "subject_gap" in body:
            slot = body["subject_gap"]
            self.require(self.concrete(actor), "property_subject_requires_entity")
            return {key: value for key, value in {**body, "roles": {**body["roles"], slot: actor}}.items()
                    if key != "subject_gap"}
        return super().with_subject(body, actor)

    def modify(self, parts, nominal):
        result = super().modify(parts, nominal)
        # A restricted noun description keeps its referent description separate
        # from the original lexical head, especially in dialogue bindings.
        entry = parts[0]
        if result.get("id") and result["entity_type"] == "thing":
            return {**result, "id": entry["surface"] + result["id"]}
        return result

    def possessive_nominal(self, parts, owner=0, head=2):
        referent, target = parts[owner], parts[head]
        self.require(self.concrete(referent) and not referent.get("members"), "possessive_owner_not_singular")
        self.require(self.concrete(target) and not target.get("members") and not target.get("ownership"),
                     "possessive_head_conflict")
        self.require(referent.get("id") != target.get("id"), "possessive_self_description")
        # Ownership here is an attributive dependency rather than a world claim.
        return {**target, "ownership": referent, "identity_constraint": "POSSESSIVE"}

    def deixis_nominal(self, parts, head=1):
        marker, item = parts[0], parts[head]
        self.require(item.get("id") and not item.get("deixis") and not item.get("members"),
                     "deictic_head_requires_unique_description")
        result = {**item, "deixis": marker["value"], "deictic_span": marker["span"]}
        if head == 2:
            classifier = parts[1]
            self.require(item["entity_class"] in classifier["allowed"], "deixis_classifier_mismatch")
            result["classifier"] = classifier["surface"]
        return result

    def nominal_region(self, parts, de=False):
        anchor, marker = parts[0], parts[2 if de else 1]
        relation = marker["value"]
        self.require(anchor.get("id") and not anchor.get("region"), "nested_location_requires_explicit_bridge")
        self.require(anchor["entity_type"] in {"thing", "location", "organization"}, "location_anchor_not_spatial")
        if relation in {"INTERIOR", "EXTERIOR"}:
            self.require(anchor["entity_class"] in {"location", "container", "building", "facility", "organization"}
                         or anchor["entity_type"] in {"location", "organization"}, "interior_requires_bounded_anchor")
        return {**anchor, "entity_type": "location", "entity_class": "location",
                "region": relation, "anchor_id": anchor["id"], "anchor_sense_id": anchor.get("sense_id"),
                "span": [anchor["span"][0], marker["span"][1]]}

    def quantifier_nominal(self, parts, head):
        marker, item = parts[0], parts[head]
        self.require(item.get("quantity") is None and not item.get("quantifier") and not item.get("members")
                     and not item.get("deixis"),
                     "quantifier_overlapping_nominal")
        result = {**item, "quantifier": marker["value"], "quantifier_span": marker["span"]}
        if head == 2:
            classifier = parts[1]
            self.require(item["entity_class"] in classifier["allowed"], "quantifier_classifier_mismatch")
            result["classifier"] = classifier["surface"]
        return result

    def adjectival_property(self, parts, adjective=0, degree=None):
        term = parts[adjective]
        property_value = {"feature": term["feature"], "value": term["value"],
                          "span": term["span"], "surface": term["surface"]}
        if degree is not None:
            property_value["degree"] = parts[degree]["value"]
        return {"kind": "RELATION", "relation": "PROPERTY", "subject_gap": "entity",
                "roles": {"entity": None, "property": term["surface"]}, "attribute": property_value}

    def property_clause(self, parts, adjective):
        return self.with_subject(self.adjectival_property(parts, adjective=adjective), parts[0])

    def graded_attributive(self, parts):
        degree, adjective, _, head = parts
        modified = self.modify((adjective, head), nominal=1)
        return {**modified, "modifiers": [{**modified["modifiers"][0], "degree": degree["value"]},
                                          *modified["modifiers"][1:]],
                "id": degree["surface"] + modified["id"] if modified.get("id") else None}

    def nominal_copula(self, parts, subject=0, complement=2, mode="CLASSIFY", negate=False):
        left, right = parts[subject], parts[complement]
        self.require(self.concrete(left) and self.concrete(right), "copular_arguments_require_nominals")
        self.require(not right.get("members") and not right.get("reference"), "predicative_description_required")
        value = {"kind": "RELATION", "relation": mode,
                 "roles": {"entity": left, "class_description": right}}
        return {"kind": "OPERATOR", "operator": "NEGATION", "body": value} if negate else value

    def possession(self, parts, holder=0, target=2, relation="POSSESSION", negation=None, strict=False,
                   continuation=None):
        left, right = parts[holder], parts[target]
        self.require(left.get("id") and right.get("id") and left["id"] != right["id"], "possessive_arguments_conflict")
        self.require(left["entity_type"] in {"thing", "person", "organization"}, "possessor_not_licensed")
        value = {"kind": "RELATION", "relation": relation, "roles": {"holder": left, "possessed": right}}
        if negation is not None:
            marker = parts[negation]
            self.require(marker["operator"] == "NEGATION" and (not strict or marker["surface"] == "没有"),
                         "possessive_negation_requires_meiyou")
            value = self.prefix((marker, value))
        if continuation is not None:
            cue = parts[continuation]
            self.require(cue["feature"] == "continuation", "continued_absence_requires_continuative")
            value = self.event_adverb((cue, value))
        return value

    def presentational(self, parts, location, predicate, introduced, aspect=None):
        site, frame, nominal = parts[location], parts[predicate], parts[introduced]
        self.role("location", site)
        self.require(frame["predicate"] in {"坐", "站", "躺", "住", "挂", "停", "摆", "放在"},
                     "posture_or_placement_required")
        return {"kind": "RELATION", "relation": "PRESENT_AT", "aspect":
                parts[aspect]["aspect"] if aspect is not None else None, "predicate_class_id": frame["class_id"],
                "predicate": frame["predicate"], "roles": {"location": site, "entity": nominal}}

    def locative_relation(self, parts, entity, location, mode):
        thing, site = parts[entity], parts[location]
        self.role("location", site)
        self.require(self.concrete(thing), "location_entity_required")
        return {"kind": "RELATION", "relation": mode, "roles": {"entity": thing, "location": site}}

    def motion_posture(self, parts, alignment):
        subject, frame, place, marker = parts
        self.require(frame["predicate"] in {"坐", "站", "躺", "住", "停"}, "static_posture_required")
        site = self.nominal_region((place, marker))
        return {"kind": "RELATION", "relation": alignment, "predicate": frame["predicate"],
                "predicate_class_id": frame["class_id"], "roles": {"entity": subject, "location": site}}

    def anchored_position(self, parts):
        subject, _, place, marker = parts
        return self.locative_relation((subject, self.nominal_region((place, marker))), 0, 1, "AT")

    def event_adjunct(self, parts, marker, target, verb, role):
        descriptor = parts[marker]
        argument = parts[target]
        body = deepcopy(parts[verb])
        self.require(body["kind"] == "EVENT", "adjunct_requires_event")
        if role in {"location", "origin", "destination", "route"}:
            self.role("location", argument)
        elif role in {"companion", "beneficiary"}:
            self.require(argument["entity_type"] in {"person", "organization"}, "adjunct_requires_social_entity")
        elif role == "instrument":
            self.require(argument["entity_type"] == "thing" and not argument.get("members"),
                         "instrument_requires_concrete_thing")
        elif role == "about":
            self.require(self.concrete(argument), "invalid_topic_domain")
        self.require(role not in body.get("roles", {}) and role not in body.get("adjuncts", {}),
                     "event_adjunct_role_already_bound")
        return {**body, "adjuncts": {**body.get("adjuncts", {}), role: argument},
                "adjunct_markers": {**body.get("adjunct_markers", {}), role: descriptor["surface"]}}

    def event_adverb(self, parts, adv=0, body=1):
        marker, proposition = parts[adv], parts[body]
        scales = {"continuation": "CONTINUATIVE", "repeat": "ITERATIVE", "change": "ALREADY",
                  "frequency": "HABITUAL", "manner": "MANNER", "scalar": "SUDDEN"}
        op = scales[marker["feature"]]
        if proposition.get("operator") == op and proposition.get("marker") == marker["surface"]:
            raise self.reject("identical_adv_scope")
        return {"kind": "OPERATOR", "operator": op, "marker": marker["surface"],
                "body": proposition, "marker_span": marker["span"]}

    def aspect_scope(self, parts, prefix, body, force=None):
        marker, proposition = parts[prefix], parts[body]
        tag = force or marker["value"]
        self.require(proposition.get("operator") != tag, "aspect_scope_repeated")
        return {"kind": "OPERATOR", "operator": tag, "marker": marker["surface"],
                "aspectual_scope": "EVENT_OR_STATE", "body": proposition}

    def phase_scope(self, parts, marker, body, phase):
        cue, value = parts[marker], parts[body]
        return {"kind": "TEMPORAL", "time": cue["surface"], "phase": phase, "body": value}

    def sentential_particle(self, parts, proposition, particle):
        body, marker = parts[proposition], parts[particle]
        if marker["value"] == "CHANGE_OF_STATE" and body["kind"] == "EVENT":
            # The bounded le2 contract is stative. An eventive placement has
            # the independently licensed aspectual le1 reading.
            self.require(body["predicate"] in {"喜欢", "认识", "相信", "拥有"},
                         "sentential_le_requires_stative_proposition")
        return {"kind": "OPERATOR", "operator": marker["value"], "marker": marker["surface"],
                "body": body, "scope": "PROPOSITION"}

    def result_identity(self, parts, adjective, nominal):
        result = self.modify(parts, nominal=nominal)
        self.require(parts[adjective]["feature"] in {"HEIGHT", "WEIGHT", "LENGTH", "SIZE", "COLOR",
                                                   "AGE", "LOOK", "CLEANLINESS", "SPEED"},
                     "adjectival_nominal_feature_outside_contract")
        return result

    def relative_object(self, parts, actor, frame, head, aspect=None, operator=None):
        head_value = parts[head]
        self.require(head_value.get("id") is not None and not head_value.get("relative"),
                     "relative_requires_unattached_head")
        body = self.event(parts, frame, obj=head, subject=actor, asp=aspect)
        restriction = self.prefix((parts[operator], body)) if operator is not None else body
        return {**head_value, "relative": restriction, "relative_role": body["object_role"],
                "relative_role_binding": "HEAD_AS_OBJECT"}

    def relative_subject(self, parts, frame, head, obj=None, aspect=None):
        verb, target = parts[frame], parts[head]
        self.require(target.get("id") is not None and not target.get("relative"), "relative_requires_unattached_head")
        body = self.event(parts, frame, obj=obj, subject=head, asp=aspect, transitive=obj is not None)
        return {**target, "relative": body, "relative_role": verb["subject_role"],
                "relative_role_binding": "HEAD_AS_SUBJECT"}

    def directional_motion(self, parts, path, destination=None, theme=None, verb=None, aspect=None, subject=None,
                           implicit=False):
        marker = parts[path]
        value = marker.get("value") or MOTION_PATHS.get(marker["surface"][:1])
        self.require(value is not None, "unlicensed_motion_path")
        if implicit:
            self.require(value.endswith(("TOWARD", "AWAY")), "unbounded_path_requires_destination")
        location = parts[destination] if destination is not None else None
        if location is not None:
            self.role("location", location)
        if verb is not None:
            frame = parts[verb]
            self.require(frame["predicate"] in {"拿", "搬", "带", "推", "拉", "捡", "抱", "抬", "运", "提", "取",
                                               "拖", "送", "丢", "扔", "放在", "塞", "倒", "递", "挪", "移"},
                         "directional_partner_not_motion_or_caused_motion")
            base = self.event(parts, verb, obj=theme, subject=subject, asp=aspect)
        else:
            base = {"kind": "EVENT", "predicate": marker["surface"], "roles": {"mover": None},
                    "subject_role": "mover", "object_role": None, "suppressed_roles": [],
                    "aspect": parts[aspect]["aspect"] if aspect is not None else None,
                    "predicate_class_id": marker.get("class_id", "OA:SC01:MARKER:DIRECTION"),
                    "predicate_span": marker["span"]}
        if location is not None:
            base["roles"]["location"] = location
        return {**base, "path": value, "path_span": marker["span"]}

    def degree_comparison(self, parts, left, right, adjective, mode, degree=None):
        a, b, prop = parts[left], parts[right], parts[adjective]
        if a["entity_type"] != b["entity_type"]:
            # Locatives can be compared with adjectives such as 高/长, but
            # cross-kind scalar comparison needs an explicit dimension bridge.
            raise self.reject("comparison_cross_kind")
        self.require(prop["feature"] in {"HEIGHT", "WEIGHT", "LENGTH", "SIZE", "SPEED", "AGE"},
                     "nongradable_comparison")
        return {"kind": "RELATION", "relation": mode, "roles": {"subject": a, "standard": b,
                "attribute": prop["surface"]}, "dimension": prop["feature"],
                "measure": parts[degree]["value"] if degree is not None else None}

    def alternative_question(self, parts, left, right):
        option1, option2 = parts[left], parts[right]
        self.require(self.meaning_core(option1) != self.meaning_core(option2), "identical_alternative_question_branches")
        return {"kind": "QUESTION", "operator": "ALTERNATIVE", "query_role": "ALTERNATIVE",
                "body": {"kind": "DISCOURSE", "relation": "ALTERNATIVE", "left": option1, "right": option2}}

    def meaning_core(self, value):
        if isinstance(value, list):
            return [self.meaning_core(item) for item in value]
        if isinstance(value, dict):
            return {name: self.meaning_core(item) for name, item in value.items()
                    if name != "evidence_ids" and not name.endswith(("span", "span_turn"))}
        return value

    def factive_negation(self, parts, subject, marker, attitude, complement):
        fact = self.attitude(tuple(parts[index] for index in (subject, attitude, complement)))
        return {"kind": "OPERATOR", "operator": parts[marker]["operator"],
                "scope": "ATTITUDE_NOT_COMPLEMENT", "body": fact}

    def conditional_requirement(self, parts, antecedent, consequent, mode, left_marker=None, right_marker=None,
                                actor=None):
        if left_marker is not None and right_marker is not None:
            self.require(parts[left_marker]["value"] == parts[right_marker]["value"],
                         "incompatible_conditional_pair")
        left, right = parts[antecedent], parts[consequent]
        if actor is not None:
            left = self.with_subject(left, parts[actor])
            right = self.with_subject(right, parts[actor])
        return {"kind": "DISCOURSE", "relation": mode, "left": left, "right": right,
                "truth_commitment": "UNASSERTED_BRANCHES"}

    def temporal_order(self, parts, reference, matrix, mode, conjunct=None):
        if conjunct is not None:
            marker = parts[conjunct]["value"]
            self.require(marker == mode, "temporal_marker_direction_mismatch")
        return {"kind": "DISCOURSE", "relation": mode, "left": parts[reference], "right": parts[matrix],
                "time_anchor": "REFERENCE_EVENT", "certainty": "RELATIVE_ONLY"}

    def coordination_event(self, parts, left, right, relation, actor=None):
        first, second = parts[left], parts[right]
        if actor is not None:
            first, second = self.with_subject(first, parts[actor]), self.with_subject(second, parts[actor])
        return {"kind": "DISCOURSE", "relation": relation, "left": first, "right": second,
                "shared_subject": actor is None and first["kind"] == second["kind"] == "EVENT" and
                first["roles"].get(first.get("subject_role")) is None and
                second["roles"].get(second.get("subject_role")) is None}

    def explanatory_marker(self, parts, a, marker, b):
        left, right = parts[a], parts[b]
        mode = parts[marker]["value"]
        self.require(left["kind"] not in {"QUESTION", "REQUEST"} and right["kind"] not in {"QUESTION", "REQUEST"},
                     "discourse_connector_requires_propositions")
        return {"kind": "DISCOURSE", "relation": mode, "left": left, "right": right}

    def de_assessment(self, parts, event, degree, adjective):
        body, marker, prop = parts[event], parts[degree] if degree is not None else None, parts[adjective]
        self.require(body["kind"] == "EVENT" and body.get("result") is None, "assessment_requires_unassessed_event")
        return {**body, "assessment": {"feature": prop["feature"], "value": prop["value"],
                                       "degree": marker["value"] if marker is not None else None,
                                       "span": prop["span"]}}

    def focus_proposition(self, parts, marker, body, focus=None):
        restriction = parts[marker]
        value = parts[body]
        if focus is not None:
            value = self.with_subject(value, parts[focus])
        return {"kind": "OPERATOR", "operator": restriction["value"],
                "focus_span": parts[focus]["span"] if focus is not None else restriction["span"],
                "body": value}

    def distributed_predication(self, parts, actor, marker, body):
        subject = parts[actor]
        self.require(subject.get("members") or subject.get("quantifier") or subject.get("quantity", 0) not in {0, None, 1},
                     "distributive_domain_requires_multiple_members")
        return {"kind": "OPERATOR", "operator": parts[marker]["value"],
                "body": self.with_subject(parts[body], subject), "domain": subject}

    def conditional_infix(self, parts, antecedent, actor, vp, mode):
        consequent = self.with_subject(parts[vp], parts[actor])
        return self.conditional_requirement((parts[antecedent], consequent), 0, 1, mode)

    def distinct_entities(self, parts):
        left, _, right, _ = parts
        self.require(left.get("id") and right.get("id") and left["id"] != right["id"],
                     "difference_requires_distinct_referents")
        return {"kind": "RELATION", "relation": "DIFFERENT", "roles": {"left": left, "right": right}}

    def alternative_classification(self, parts, subject, left, right):
        first = self.nominal_copula(parts, subject=subject, complement=left)
        second = self.nominal_copula(parts, subject=subject, complement=right)
        return self.alternative_question((first, second), left=0, right=1)

    def discourse_topic(self, parts, topic, content):
        descriptor, value = parts[topic], parts[content]
        self.require(descriptor.get("id") and not descriptor.get("members"), "topic_requires_referent")
        return {**value, "discourse_topic": {"id": descriptor["id"], "span": descriptor["span"],
                                             "scope": "TOPIC_DOMAIN"}}

    def cleft_focus(self, parts, focus, content):
        descriptor, value = parts[focus], parts[content]
        self.require(descriptor.get("id") and value["kind"] in {"EVENT", "RELATION"}, "cleft_requires_atomic_content")
        return {"kind": "OPERATOR", "operator": "CLEFT_FOCUS", "focus": descriptor, "body": value}

    def correction_assertion(self, parts, correction, content):
        marker, value = parts[correction], parts[content]
        self.require(value["kind"] == "EVENT" and value["roles"].get(value["subject_role"]),
                     "explicit_correction_requires_complete_event")
        # Reconciling this proposed replacement with earlier state is a
        # session operation. The chart itself never mutates dialogue state.
        return {**value, "discourse_update": {"kind": "EXPLICIT_RESTATEMENT",
                                              "supported_replacement_only": True,
                                              "marker": marker["surface"]}}

    def calendar_component(self, parts, field):
        value = parts[0]["value"]
        lo, hi = {"year": (1, 9999), "month": (1, 12), "day": (1, 31)}[field]
        self.require(lo <= value <= hi, "calendar_component_out_of_range:" + field)
        return {"kind": "CALENDAR", "precision": field, field: value,
                "span": [parts[0]["span"][0], parts[1]["span"][1]]}

    def calendar_join(self, parts, precision):
        order = {"year": 0, "month": 1, "day": 2}
        seen = [order[part["precision"]] for part in parts]
        self.require(seen == sorted(set(seen)), "calendar_components_not_ordered")
        put = {key: value for item in parts for key, value in item.items() if key in order}
        if "month" in put and "day" in put:
            try:
                date(put.get("year", 2000), put["month"], put["day"])
            except ValueError as error:
                raise self.reject("calendar_date_invalid") from error
        return {**put, "kind": "CALENDAR", "precision": precision,
                "span": [parts[0]["span"][0], parts[-1]["span"][1]]}

    def calendar_scope(self, parts, anchor, body, cue=None):
        reference = parts[anchor]
        proposition = parts[body]
        self.require(not (proposition.get("kind") == "TEMPORAL" and
                          proposition.get("anchor", {}).get("kind") == "CALENDAR"),
                     "adjacent_calendar_anchors_must_compose_before_attachment")
        mode = parts[cue]["value"] if cue is not None else "AT"
        pieces = [str(reference[key]) + suffix for key, suffix in (("year", "年"), ("month", "月"), ("day", "日"))
                  if key in reference]
        return {"kind": "TEMPORAL", "time": "".join(pieces), "anchor": reference,
                "relation_to_anchor": mode, "body": proposition}

    def value_duration(self, parts):
        amount, unit = parts
        self.require(0 < amount["value"] <= 10_000, "duration_positive_bounded_count_required")
        return {"kind": "DURATION", "amount": amount["value"], "calendar_unit": unit["value"],
                "span": [amount["span"][0], unit["span"][1]]}

    def duration_scope(self, parts, event, duration):
        base, value = parts[event], parts[duration]
        self.require(base["kind"] == "EVENT" and "duration" not in base, "duration_requires_unbounded_event")
        self.require(base.get("aspect") != "PERFECTIVE", "duration_not_direct_on_perfective")
        return {**base, "duration": value}

    def quantity_measure(self, parts, mode="MEASURE"):
        amount, unit = parts
        self.require(amount["value"] > 0, "measurement_positive_count_required")
        return {"kind": "MEASUREMENT", "measurement_type": mode, "amount": amount["value"],
                "unit": unit["value"], "span": [amount["span"][0], unit["span"][1]]}

    def scalar_measurement(self, parts, entity, marker, measurement):
        subject, indicator, amount = parts[entity], parts[marker], parts[measurement]
        self.require(self.concrete(subject), "measurement_requires_concrete_entity")
        dimension = indicator["value"]
        self.require(amount["unit"] in {"LENGTH": {"M", "CM", "KM"}, "MASS": {"KG", "GRAM"},
                                       "VOLUME": {"L", "ML"}}[dimension], "measurement_unit_mismatch")
        return {"kind": "RELATION", "relation": "MEASURE", "dimension": dimension,
                "roles": {"entity": subject, "measure": amount["amount"]}, "measurement": amount}

    def role_change(self, parts, actor, operator, descriptor):
        subject, marker, category = parts[actor], parts[operator], parts[descriptor]
        self.require(subject["entity_type"] in {"person", "organization"} and self.concrete(category)
                     and not category.get("reference"), "role_change_requires_eligible_entity")
        return {"kind": "RELATION", "relation": marker["value"],
                "roles": {"entity": subject, "new_class": category}, "transition": "CLASS_MEMBERSHIP"}

    def content_completion(self, parts, predicate, obj, comp, subject=None, suppress=False):
        self.require(parts[comp]["surface"] == "完", "completion_requires_exact_result_value")
        result = self.event(parts, predicate, obj=obj, subject=subject, suppressed=suppress)
        self.require(result["predicate"] in {"写", "读", "阅读", "看", "吃", "喝", "整理", "洗", "画", "学习", "理解"},
                     "completion_requires_delimited_activity")
        return {**result, "result": "完", "achievement": "DELIMITED_ACTIVITY"}

    def give_location(self, parts, pred=0, theme=None, location=None, subject=None):
        frame = parts[pred]
        self.require(frame.get("extra_role") == "location", "placement_required")
        original = self.event(parts, pred, obj=theme, extra=location, subject=subject)
        return {**original, "locative_postcondition": "TARGET_OCCUPIED_IN_EVENT"}

    def nominalize(self, parts, property=0):
        description = parts[property]
        self.require(description["kind"] != "REQUEST", "nominalized_request_not_licensed")
        return {"kind": "nominal", "head": "的结构", "id": None,
                "entity_type": "thing", "entity_class": "description", "span": None,
                "sense_id": None, "reference": "description_gap", "modifiers": [],
                "quantity": None, "classifier": None, "description": description, "evidence_ids": []}

    def nominalize_property(self, parts):
        description = self.adjectival_property(parts, adjective=1, degree=0)
        return self.nominalize((description,))

    def resemblance(self, parts, left=0, right=2):
        target, standard = parts[left], parts[right]
        self.require(target["entity_type"] == standard["entity_type"] and
                     target.get("id") != standard.get("id"), "simile_requires_comparable_distinct_nominals")
        return {"kind": "RELATION", "relation": "RESEMBLANCE", "roles": {"entity": target, "standard": standard}}

    def negated_alternative(self, parts, left, right):
        rejected, positive = parts[left], parts[right]
        self.require(self.meaning_core(rejected) != self.meaning_core(positive), "contrast_requires_distinct_branches")
        return {"kind": "DISCOURSE", "relation": "CORRECTIVE_CONTRAST",
                "left": {"kind": "OPERATOR", "operator": "NEGATION", "body": rejected},
                "right": positive}

    def potential_complement(self, parts, verb, polarity, marker, target):
        frame, completion = parts[verb], parts[marker]
        self.require(frame["predicate"] in {"开", "拿", "搬", "读", "写", "吃", "喝", "看", "洗", "找"},
                     "potential_result_requires_action")
        base = self.event(parts, verb, obj=target)
        verb_form = {"完": "COMPLETION", "到": "REACH", "开": "OPEN"}[completion["value"]]
        return {"kind": "OPERATOR", "operator": parts[polarity]["value"],
                "body": {**base, "result": verb_form},
                "authority": "POTENTIAL_WITHOUT_ACTUALITY"}

