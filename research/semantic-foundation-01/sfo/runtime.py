"""Isolated explicit student. Codex, 2026-12-01. No models, network, or world writes."""

from copy import deepcopy

from .inject import InjectionRelease, canonical_sha, chart_module
from .runtime_lexicon import LexicalClasses, TEACHER_EVIDENCE
from .runtime_semantics import SemanticDefs, compile_grammar

ARMS = frozenset({"TEACHER_INJECTED", "COMBINED_EXPLICIT", "SOURCE_IMPORTED", "HAND_AUTHORED"})


class DiscourseProblem(ValueError):
    def __init__(self, reason, *, candidates=(), role=None):
        super().__init__(reason)
        self.candidates = candidates
        self.role = role


def id_of(value):
    if isinstance(value, dict):
        if value.get("members"):
            return [id_of(item) for item in value["members"]]
        return value["id"]
    return value


def stamp(value, turn):
    if isinstance(value, list):
        return [stamp(branch, turn) for branch in value]
    if not isinstance(value, dict):
        return value
    copy = {key: stamp(branch, turn) for key, branch in value.items()}
    for span_key in ("span", "predicate_span", "result_span"):
        if value.get(span_key) is not None:
            copy[f"{span_key}_turn"] = turn
    return copy


def contextual_binding(antecedent, mention=None):
    return {**antecedent, "span": mention.get("span") if mention else None,
            "span_turn": mention.get("span_turn") if mention else None,
            "antecedent": {"id": antecedent["id"], "span": antecedent.get("span"),
                           "turn": antecedent.get("span_turn")}}


def present(value):
    """Expose role values as IDs and keep their complete typed bindings alongside."""
    if value["kind"] == "nominal":
        return {**value, "kind": "NOMINAL"}
    result = {key: item for key, item in value.items()
              if key not in {"shared_subject", "suppressed_roles", "frame", "subject_role", "object_role"}}
    if "roles" in value:
        result["roles"] = {key: id_of(item) for key, item in value["roles"].items()}
        result["role_details"] = {key: item for key, item in value["roles"].items() if isinstance(item, dict)}
    if "holder" in value:
        result["holder"] = id_of(value["holder"])
        result["holder_detail"] = value["holder"]
    for key in ("left", "right", "body", "content"):
        if key in value:
            result[key] = present(value[key])
    return result


class Session:
    """A bounded research dialogue; all durable/published effects remain off-limits."""

    def __init__(self, native_root=None, arm="TEACHER_INJECTED", source_lexicon=None,
                 entities=None, released=None, directed_ili=None, em01_root=None, budget=None):
        if arm not in ARMS:
            raise ValueError(f"Unknown study arm: {arm}")
        self.arm = arm
        self.chart = chart_module(native_root) if native_root is not None else None
        self.typed = SemanticDefs(self.chart.Reject) if self.chart else None
        self.lexicon = LexicalClasses(self.chart, entities)
        self.budget = budget
        self.source_lexicon = deepcopy(source_lexicon or {})
        self.directed_ili = {}
        for row in directed_ili or ():
            if len(row) not in (2, 3) or not all(isinstance(item, str) and item for item in row):
                raise ValueError("Expected directed ILI pair with optional evidence ID")
            if (row[0], row[1]) in self.directed_ili:
                raise ValueError("Repeated directed ILI assertion")
            self.directed_ili[row[0], row[1]] = row[2] if len(row) == 3 else None

        self.release = released if released is not None else InjectionRelease.compile(em01_root=em01_root)
        if not isinstance(self.release, InjectionRelease):
            raise TypeError("Expected a validated InjectionRelease")
        self.release_id = self.release.receipt["release_id"]
        records = self.release.rules
        if self.arm == "HAND_AUTHORED":
            # This controlled small authored arm is supplementary to the separately run frozen production baseline.
            records = [record for record in records if record["family"] in {"subject", "active", "location"}]
        self.rules = compile_grammar(self.chart, records) if self.chart else ()
        self._refs = {}
        self._last_event = None
        self._pending = None
        self.turn = 0

    @property
    def state(self):
        return {"references": sorted(self._refs), "last_event": present(self._last_event) if self._last_event else None,
                "turn": self.turn, "pending_reference": deepcopy(self._pending["candidates"]) if self._pending else None}

    def align_ili(self, from_id, to_id):
        key = (from_id, to_id)
        status = ("RESOLVED" if key in self.directed_ili else
                  "QUARANTINED" if (to_id, from_id) in self.directed_ili else "UNKNOWN")
        reason = {"RESOLVED": "explicitly_registered_direction", "QUARANTINED": "reverse_direction_forbidden",
                  "UNKNOWN": "no_registered_direction"}[status]
        return {"kind": "DIRECTED_ILI", "status": status, "from_id": from_id, "to_id": to_id,
                "reason": reason, "evidence_id": self.directed_ili.get(key)}

    def _source_senses(self, surface):
        rows = []
        for source in self.source_lexicon.get(surface, ()):
            if not isinstance(source, dict):
                continue
            required = ("sense_id", "source_id", "version")
            evidence = source.get("evidence_ids")
            if (all(isinstance(source.get(key), str) and source[key] for key in required)
                and isinstance(evidence, (list, tuple)) and evidence
                and all(isinstance(item, str) and item for item in evidence)
                and source.get("surface", surface) == surface):
                allowed = (*required, "label", "definition", "upos", "evidence_ids", "language_profile")
                rows.append({**{key: deepcopy(source[key]) for key in allowed if key in source},
                             "authority": "SOURCE_CANDIDATE", "runtime_role_license": False})
        unique = {(row["source_id"], row["version"], row["sense_id"]): row for row in rows}
        return [unique[key] for key in sorted(unique)]

    def _local_senses(self, surface):
        if not self.chart:
            return []
        result = []
        for edge in self.lexicon.lattice(surface):
            if edge.start != 0 or edge.end != len(surface):
                continue
            data = edge.value.data
            result.append({"class_id": edge.sense_id or edge.predicate_id or edge.lexeme_id,
                           "sense_id": edge.sense_id or edge.predicate_id or edge.lexeme_id,
                           "source_id": "OA:SF01:AUTHORED", "version": "1.0.0",
                           "evidence_ids": [TEACHER_EVIDENCE], "label": data.get("entity_class", edge.category),
                           "category": edge.category, "authority": "RESEARCH_AUTHORED"})
        return result

    def lookup(self, surface, source_id=None):
        if not isinstance(surface, str):
            raise TypeError("Lexical lookup requires Unicode text")
        source = self._source_senses(surface) if self.arm in {"SOURCE_IMPORTED", "COMBINED_EXPLICIT"} else []
        local = self._local_senses(surface) if self.arm != "SOURCE_IMPORTED" else []
        senses = [row for row in source + local if source_id is None or row["source_id"] == source_id]
        status = "UNKNOWN" if not senses else "AMBIGUOUS" if len(senses) > 1 else "RESOLVED"
        records = {"kind": "LEXICAL", "surface": surface, "span": [0, len(surface)], "senses": senses} if senses else None
        trace = {"input": surface, "reason": "exact_scoped_lexical_lookup", "lexical": senses,
                 "evidence_ids": sorted({evidence for sense in senses for evidence in sense["evidence_ids"]}),
                 "decisions": [], "grammar_ids_used": [], "grammar_ids_considered": [], "chart": None,
                 "source_scope": source_id, "state_before_sha256": canonical_sha(self.state)}
        answer = "；".join(item.get("definition") or item.get("label") or item["sense_id"] for item in senses)
        return self._output(status, records, trace, answer=answer or None)

    def _output(self, status, value, trace, goals=(), answer=None):
        trace["release_id"] = self.release_id
        trace["state_after_sha256"] = canonical_sha(self.state)
        trace["answer_plan"] = {"status": status, "from_semantic_ir": value is not None,
                                "evidence_ids": trace["evidence_ids"]}
        defaults = {"UNKNOWN": "现有显式知识不足以确定含义。",
                    "AMBIGUOUS": "有多种可能的理解，请明确指的是哪一个。",
                    "REJECTED": "这次输入不满足当前语义约束。", "ERROR": "解析未完成。"}
        return {"status": status, "semantic_ir": value, "trace": trace, "state": self.state,
                "goal_candidates": list(goals), "answer": answer or defaults.get(status, ""), "model_calls": 0}

    def analyze(self, text):
        if not isinstance(text, str):
            raise TypeError("Student input requires Unicode text")
        before = canonical_sha(self.state)
        self.turn += 1
        # Preserve input offsets when trimming only terminal speech-act markers.
        normalized = text.rstrip("。？！!?")
        question = text.endswith(("？", "?")) or normalized.endswith("吗")
        if normalized.endswith("吗"):
            normalized = normalized[:-1]
        if question:
            speech = "QUESTION"
        elif text.endswith(("！", "!")):
            speech = "EXCLAMATION"
        else:
            speech = "STATEMENT"
        trace = {"input": text, "analyzed_span": [0, len(normalized)], "state_before_sha256": before,
                 "speech_act": speech, "evidence_ids": [], "decisions": [],
                 "lexical": [], "grammar_ids_used": [], "grammar_ids_considered": [], "chart": None}
        for suffix in ("是什么意思", "的意思是什么"):
            if normalized.endswith(suffix) and len(normalized) > len(suffix):
                value = self.lookup(normalized[:-len(suffix)])
                value["trace"].update(input=text, analyzed_span=[0, len(normalized)], state_before_sha256=before)
                return value
        if self.arm == "SOURCE_IMPORTED" or not self.chart:
            value = self.lookup(normalized)
            value["trace"].update(input=text, analyzed_span=[0, len(normalized)], state_before_sha256=before)
            return value
        if not normalized:
            trace["reason"] = "empty_input"
            return self._output("UNKNOWN", None, trace)

        result = self.chart.parse(normalized, self.lexicon.lattice(normalized), self.rules,
                                  roots=("S", "NP", "R", "MORPH", "VP"), budget=self.budget)
        trace["chart"] = result
        chart_events = result["trace"]
        ancestry = set(chart_events[-1]["best_ancestry"])
        trace["lexical"] = [event for event in chart_events if event["event"] == "lexical_edge"]
        grammar = [event for event in chart_events if event["event"] == "construction_applied"]
        trace["grammar_ids_used"] = sorted({e["construction_id"] for e in grammar if e["node"] in ancestry})
        trace["grammar_ids_considered"] = sorted(
            {e["construction_id"] for e in grammar} | {e["class_id"] for e in result["rejections"] if e["class_id"]})
        evidence = {item for e in grammar if e["node"] in ancestry for item in e.get("source", ())}
        if any(e["node"] in ancestry for e in trace["lexical"]):
            evidence.add(TEACHER_EVIDENCE)
        trace["evidence_ids"] = sorted(evidence)
        if result["status"] != "OK":
            reasons = {"BUDGET_EXCEEDED": "search_budget_exhausted", "AMBIGUOUS": "equal_rank_distinct_semantics"}
            trace["reason"] = reasons.get(result["status"], "no_complete_typed_derivation")
            if self.arm == "COMBINED_EXPLICIT" and not question and result["status"] == "UNKNOWN":
                if self._source_senses(normalized):
                    value = self.lookup(normalized)
                    value["trace"].update(input=text, analyzed_span=[0, len(normalized)], state_before_sha256=before)
                    return value
            status = "UNKNOWN" if result["status"] == "BUDGET_EXCEEDED" else result["status"]
            if status == "UNKNOWN" and result["rejections"] and not result["metrics"]["uncovered_offsets"]:
                status = "REJECTED"
            return self._output(status, None, trace)

        raw = stamp(result["semantic_ir"]["data"], self.turn)
        kind = raw["kind"]
        if kind == "QUESTION":
            question = True
            speech = trace["speech_act"] = "QUESTION"
        try:
            if kind in {"REPAIR", "CLARIFICATION"}:
                if question:
                    raise DiscourseProblem("questions_cannot_revise")
                interpreted = self._revise(raw, trace)
            else:
                interpreted = self._resolve(raw, self._refs, self._last_event, trace["decisions"])
        except DiscourseProblem as issue:
            trace["reason"] = str(issue)
            if len(issue.candidates) > 1:
                if kind == "EVENT" and not question:
                    self._pending = {"value": raw, "role": issue.role, "candidates": list(issue.candidates)}
                trace["reference_candidates"] = list(issue.candidates)
                return self._output("AMBIGUOUS", None, trace)
            status = "REJECTED" if kind in {"REPAIR", "CLARIFICATION"} else "UNKNOWN"
            return self._output(status, None, trace)

        if not question:
            self._remember(interpreted)
        public = present(interpreted)
        goals = []
        if kind == "REQUEST" and not question:
            goals.append({"kind": "GoalCandidate", "status": "CANDIDATE", "executable": False,
                          "authority": "UNAUTHORIZED", "content": public["content"],
                          "predicate": public["content"].get("predicate"),
                          "roles": public["content"].get("roles", {}), "evidence_ids": trace["evidence_ids"]})
        if question:
            trace["question_ir"] = public if public["kind"] == "QUESTION" else {
                "kind": "QUESTION", "operator": "POLAR", "body": public}
        trace["syntax"] = self._project_syntax(public, result, trace["grammar_ids_used"], self.turn)
        trace["reason"] = "explicit_typed_derivation"
        return self._output("RESOLVED", public, trace, goals, self._realize(public, speech, bool(goals)))

    def _compatible(self, value, role, predicate):
        try:
            self.typed.role(role, value, predicate)
        except self.chart.Reject:
            return False
        return True

    def _reference(self, proposed, role, event, refs, last, decisions):
        if proposed is not None and proposed.get("members"):
            return {**proposed, "members": [self._reference(item, role, event, refs, last, decisions)
                                           for item in proposed["members"]]}
        predicate = event["predicate"]
        if proposed is not None and proposed.get("id") is not None:
            return proposed
        if proposed is None and role in event.get("suppressed_roles", ()):
            return None
        if proposed is None and last is not None:
            previous = last["roles"].get(role)
            if previous is None and role == event.get("subject_role"):
                previous = last["roles"].get(last["subject_role"])
            if previous is None and role == event.get("object_role"):
                previous = last["roles"].get(last["object_role"])
            if previous is not None and self._compatible(previous, role, predicate):
                decisions.append({"decision": "ellipsis", "role": role, "selected": id_of(previous),
                                  "antecedent_turn": previous.get("span_turn")})
                return contextual_binding(previous)
        if proposed is None:
            raise DiscourseProblem(f"unfilled:{role}", role=role)
        candidates = [value for value in refs.values()
                      if value["entity_type"] == proposed["entity_type"] and self._compatible(value, role, predicate)]
        if proposed.get("plural"):
            raise DiscourseProblem("plural_pronoun_requires_explicit_group", role=role)
        if len(candidates) != 1:
            raise DiscourseProblem(f"reference:{role}", candidates=tuple(v["id"] for v in candidates), role=role)
        selected = candidates[0]
        decisions.append({"decision": "pronoun", "role": role, "span": proposed["span"],
                          "selected": id_of(selected), "candidate_ids": [id_of(item) for item in candidates],
                          "antecedent_turn": selected.get("span_turn")})
        return contextual_binding(selected, proposed)

    def _resolve(self, value, refs, last, decisions):
        kind = value["kind"]
        if kind == "EVENT":
            roles = {name: self._reference(item, name, value, refs, last, decisions)
                     for name, item in value["roles"].items()}
            return {**value, "roles": roles}
        if kind in {"OPERATOR", "TEMPORAL", "QUOTE"}:
            return {**value, "body": self._resolve(value["body"], refs, last, decisions)}
        if kind == "DISCOURSE":
            left = self._resolve(value["left"], refs, last, decisions)
            if value["relation"] in {"SEQUENCE", "CAUSE", "CONTRAST", "CONCESSION"} and left["kind"] == "EVENT":
                refs = {**refs, **self._entities(left)}
                last = left
            right = self._resolve(value["right"], refs, last, decisions)
            return {**value, "left": left, "right": right}
        if kind == "ATTITUDE":
            holder = value["holder"]
            if not holder.get("id"):
                holder = self._reference(holder, "actor", {"predicate": value["predicate"]}, refs, last, decisions)
            return {**value, "holder": holder, "content": self._resolve(value["content"], refs, last, decisions)}
        if kind == "REQUEST":
            content = value["content"]
            # An imperative's implicit addressee denotes the dialogue partner, never a permission grant.
            partner = {"kind": "nominal", "id": "ADDRESSEE", "head": "受话者",
                       "entity_type": "person", "entity_class": "person", "span": None, "sense_id": None,
                       "modifiers": [], "quantity": None, "classifier": None, "evidence_ids": []}
            if not value["roles"]:
                content = self.typed.with_subject(content, partner)
            return {**value, "content": self._resolve(content, refs, last, decisions)}
        if kind == "RELATION":
            roles = {}
            for name, item in value["roles"].items():
                if isinstance(item, dict) and item.get("reference") == "pronoun":
                    candidates = [v for v in refs.values() if v["entity_type"] == item["entity_type"]]
                    if len(candidates) != 1:
                        raise DiscourseProblem(f"reference:{name}", candidates=tuple(v["id"] for v in candidates))
                    decisions.append({"decision": "pronoun", "role": name, "selected": candidates[0]["id"]})
                    item = contextual_binding(candidates[0], item)
                roles[name] = item
            return {**value, "roles": roles}
        return value

    def _entities(self, value):
        refs = {}

        def collect(binding):
            if not isinstance(binding, dict):
                return
            if binding.get("id"):
                refs[binding["id"]] = binding
            for member in binding.get("members", ()):
                collect(member)

        for binding in value.get("roles", {}).values():
            collect(binding)
        return refs

    def _remember(self, value):
        kind = value["kind"]
        if kind in {"EVENT", "RELATION"}:
            self._refs.update(self._entities(value))
            if kind == "EVENT":
                self._last_event = value
            self._pending = None
        elif kind == "DISCOURSE" and value["relation"] in {"SEQUENCE", "CAUSE", "CONTRAST", "CONCESSION"}:
            self._remember(value["left"])
            self._remember(value["right"])

    def _revise(self, value, trace):
        selected = value["replacement"]
        if not selected.get("id"):
            raise DiscourseProblem("revision_requires_named_referent")
        if value["kind"] == "CLARIFICATION":
            pending = self._pending
            if pending is None or selected["id"] not in pending["candidates"]:
                raise DiscourseProblem("no_matching_pending_reference")
            event = deepcopy(pending["value"])
            role = pending["role"]
            event["roles"][role] = selected
            result = self._resolve(event, self._refs, self._last_event, trace["decisions"])
        else:
            if self._last_event is None or not self._last_event["object_role"]:
                raise DiscourseProblem("no_previous_revisable_event")
            result = deepcopy(self._last_event)
            role = result["object_role"]
            old = result["roles"][role]
            if value["rejected"] is not None and id_of(old) != id_of(value["rejected"]):
                raise DiscourseProblem("correction_does_not_match_previous")
            if not self._compatible(selected, role, result["predicate"]):
                raise DiscourseProblem("correction_role_type_mismatch")
            result["roles"][role] = selected
        trace["decisions"].append({"decision": value["kind"].lower(), "role": role,
                                   "selected": selected["id"], "scope": "dialogue_only"})
        return result

    @staticmethod
    def _project_syntax(value, result, rules, turn):
        """Expose a selected constituency path and project local directed role dependencies."""
        dependencies = []

        def visit(node):
            if node["kind"] == "EVENT" and node.get("predicate_span_turn") == turn:
                for role, details in node.get("role_details", {}).items():
                    for participant in details.get("members", [details]):
                        span = participant.get("span")
                        if span is not None and participant.get("span_turn") == turn:
                            dependencies.append({"governor_span": node["predicate_span"],
                                                 "dependent_span": span, "label": f"role:{role}"})
            for key in ("left", "right", "body", "content"):
                if key in node:
                    visit(node[key])

        visit(value)
        return {"scheme": "OA-SF01-ROLE-PROJECTION-1.0", "dependency_arcs": dependencies,
                "constituent_root_node": result["selected"]["id"], "construction_ids": rules}

    @staticmethod
    def _realize(value, speech, goals):
        if goals:
            return "已得到此请求的候选语义，等待授权。"
        if speech == "QUESTION":
            return "已识别为疑问。当前研究接口没有已验证事实可供作答。"
        kind = value["kind"]
        if kind == "EVENT":
            roles = "；".join(f"{key}={item}" for key, item in value["roles"].items() if item is not None)
            return f"理解为「{value['predicate']}」事件（{roles}）。"
        if kind == "OPERATOR":
            return f"理解为含有{value['operator']}算子的内容。"
        if kind == "DISCOURSE":
            return f"识别到{value['relation']}关系。"
        if kind == "ATTITUDE":
            return f"理解为{value['holder']}的「{value['predicate']}」态度。"
        if kind == "RELATION":
            return f"识别到{value['relation']}关系。"
        if kind == "QUOTE":
            return "识别到引述内容。"
        if kind == "TEMPORAL":
            return f"内容带有「{value['time']}」时间限定。"
        if kind == "MORPHOLOGY":
            return f"「{value['surface']}」是「{value['lemma']}」的重叠形式。"
        return f"识别到名词短语「{value.get('head', '')}」。"




def main():
    import argparse
    import json
    from pathlib import Path
    import sys

    parser = argparse.ArgumentParser(description="Replay Chinese turns in the isolated explicit SF01 student.")
    parser.add_argument("--native-root", type=Path, help="Directory containing frozen GE03 chart.py")
    parser.add_argument("--em01-root", type=Path, help="Directory containing frozen EM01 memory.py")
    parser.add_argument("--arm", choices=sorted(ARMS), default="TEACHER_INJECTED")
    parser.add_argument("--source-lexicon", type=Path, help="Local JSON dictionary keyed by lexical surface")
    parser.add_argument("--directed-ili", type=Path, help="Local JSON array of explicitly directed ID pairs")
    parser.add_argument("--lookup-source", help="Read source-scoped lexical surfaces instead of parsing sentences")
    parser.add_argument("texts", nargs="*")
    arguments = parser.parse_args()
    if arguments.arm != "SOURCE_IMPORTED" and arguments.native_root is None:
        parser.error("Provide frozen --native-root for executable grammar arms")

    def local_json(path):
        return json.loads(path.read_text(encoding="utf-8-sig")) if path else None

    session = Session(arguments.native_root, arguments.arm, local_json(arguments.source_lexicon),
                      directed_ili=local_json(arguments.directed_ili), em01_root=arguments.em01_root)
    for text in arguments.texts or (line.rstrip("\r\n") for line in sys.stdin):
        result = session.lookup(text, source_id=arguments.lookup_source) if arguments.lookup_source else session.analyze(text)
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

