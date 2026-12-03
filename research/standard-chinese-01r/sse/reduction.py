"""Codex, 2026-12-03. Reviewed, context-constrained Sense Class to base concept contracts."""
from dataclasses import dataclass


VERSION = "sse-reduction-v1"
PARENT = "197446832a72e1c8a9f5ff827650d92041936b02"
FRAME_SOURCE = "research/semantic-conversion-02/scvc02/teacher.py"
PEOPLE_OR_ANIMALS = frozenset({"person", "animal"})


@dataclass(frozen=True)
class ReviewedAction:
    surface: str
    base: str
    frame: str
    relation: str
    inherit: bool
    nuance: str | None = None
    required_theme_types: frozenset[str] = frozenset()

    @property
    def sense_id(self):
        return f"SSE01:SENSE:{self.surface}:{self.frame}"

    @property
    def key(self):
        return f"sse.reduce.{self.frame}.{self.surface}"

    @property
    def inherited_sense_id(self):
        return f"frame:{self.frame}"

    @property
    def evidence(self):
        source = f"{PARENT}:{FRAME_SOURCE}#Frame[{self.frame}]"
        item = {"kind": "inherited_context_constraint", "ref": source}
        if self.inherit:
            return [item, {"kind": "reviewed_projection", "ref": f"{VERSION}:{self.key}"}]
        return [item, {"kind": "reviewed_new_sense", "ref": f"{VERSION}:{self.sense_id}"}]

    def licenses(self, ids, predicate, roles):
        if self.sense_id not in ids and not (self.inherit and self.inherited_sense_id in ids):
            return False, "MISSING_REVIEWED_SENSE"
        if self.required_theme_types:
            theme = roles.get("theme") or roles.get("patient")
            if theme is None or not self.required_theme_types.intersection(theme.get("semantic_types", ())):
                return False, "THEME_NOT_LICENSED_FOR_SENSE"
        selected = predicate.get("selected_sense")
        if selected and selected not in {self.sense_id, self.inherited_sense_id}:
            return False, "OTHER_SENSE_ALREADY_SELECTED"
        return True, "ROLE_AND_SENSE_CONTRACT"


_ACTIONS = (
    ReviewedAction("打", "打", "hit-person", "canonical", True, required_theme_types=PEOPLE_OR_ANIMALS),
    ReviewedAction("殴打", "打", "hit-person", "subtype_of", True, "殴击", PEOPLE_OR_ANIMALS),
    ReviewedAction("击打", "打", "hit-person", "subtype_of", True, "击打方式明确", PEOPLE_OR_ANIMALS),
    ReviewedAction("暴打", "打", "hit-person", "subtype_of", False, "猛烈", PEOPLE_OR_ANIMALS),
    ReviewedAction("买", "买", "buy", "canonical", True),
    ReviewedAction("购买", "买", "buy", "same_frame_projection", True, "购买用词"),
    ReviewedAction("购入", "买", "buy", "same_frame_projection", True, "以购买方式取得"),
    ReviewedAction("吃", "吃", "eat", "canonical", True),
    ReviewedAction("食用", "吃", "eat", "same_frame_projection", True, "食用用词"),
)
_BY_FORM = {form: tuple(action for action in _ACTIONS if action.surface == form)
            for form in {action.surface for action in _ACTIONS}}
_INTENSIFIERS = frozenset({"狠狠", "狠狠地", "猛烈", "猛烈地"})


def registry():
    """Expose only contracts whose explicit checks are actually used by reduction."""
    return [{"id": action.key, "version": VERSION, "surface": action.surface,
             "sense_id": action.sense_id,
             "parent_sense_id": action.inherited_sense_id if action.inherit else None,
             "base_concept": action.base, "base_concept_id": f"SSE01:CONCEPT:{action.frame}",
             "relation": action.relation, "licensed_theme_types": sorted(action.required_theme_types),
             "lexical_nuance": action.nuance, "native_evidence": action.evidence} for action in _ACTIONS]


def action_senses(surface):
    """Review rows are validation candidates, and do not themselves select a sense."""
    return [{"pos": "VERB", "type": "event", "semantic_type": "event", "source": "SSE01-REVIEWED",
             "native_pos": "VERB", "sense_id": action.sense_id, "frequency": 0,
             "confidence": "reviewed", "evidence": [item["ref"] for item in action.evidence]}
            for action in _BY_FORM.get(surface, ())]


def _source_ids(predicate, tokens, surface):
    ids = {item.get("sense_id") if isinstance(item, dict) else item
           for item in predicate.get("sense_candidates", ())}
    head_index = predicate.get("head_index")
    if type(head_index) is int and 0 <= head_index < len(tokens):
        token = tokens[head_index]
        token_surface = token.get("surface", token.get("text"))
        token_span = token.get("span", [token.get("start"), token.get("end")])
        if token_surface == surface and token_span == predicate.get("head_span"):
            ids.update(item.get("sense_id") if isinstance(item, dict) else item
                       for item in token.get("sense_candidates", token.get("senses", ())))
    return ids


def reduce_concepts(tokens, cores, modifiers, *, disabled=()):
    """Apply actual licensed abstraction without replacing the original predicate or roles."""
    disabled = frozenset(disabled)
    answers = []
    for core in cores:
        if not (predicate := core.get("predicate")):
            continue
        surface = predicate["head"]
        ids = _source_ids(predicate, tokens, surface)
        roles = core.get("role_mentions", {})
        decisions = []
        eligible = []
        for action in _BY_FORM.get(surface, ()):
            if ({action.key, action.sense_id, action.inherited_sense_id, VERSION} & disabled):
                valid, reason = False, "CONTRACT_DISABLED"
            else:
                valid, reason = action.licenses(ids, predicate, roles)
            decisions.append({"rule": action.key, "sense": action.sense_id, "licensed": valid, "reason": reason})
            if valid:
                eligible.append(action)
        residual = {"surface": surface, "predicate_span": predicate.get("head_span"),
                    "voice": core.get("voice"), "scope": core.get("scope"),
                    "modifiers": [item for item in modifiers if item["target"] == predicate["id"]]}
        if len(eligible) != 1:
            answers.append({"core_id": core["id"], "predicate_id": predicate["id"],
                            "source_sense": predicate.get("selected_sense"), "base_concept": None,
                            "relation": "unmapped", "status": "UNMAPPED", "residual": residual,
                            "evidence": [], "candidates": decisions,
                            "reason": "AMBIGUOUS_REVIEWED_CONTRACTS" if eligible else "NO_LICENSED_CONTRACT"})
            continue
        selected = eligible[0]
        source_id = (selected.inherited_sense_id if selected.inherit and selected.inherited_sense_id in ids
                     else selected.sense_id)
        intensity = [item["value"] for item in residual["modifiers"]
                     if item.get("kind") in {"manner", "degree"} and item.get("value") in _INTENSIFIERS]
        residual.update(lexical_nuance=selected.nuance, overt_degree=intensity)
        answers.append({"core_id": core["id"], "predicate_id": predicate["id"],
                        "source_sense": source_id, "base_concept": selected.base,
                        "base_concept_id": f"SSE01:CONCEPT:{selected.frame}", "relation": selected.relation,
                        "status": "MAPPED", "rule": selected.key, "residual": residual,
                        "evidence": selected.evidence, "candidates": decisions,
                        "scope": core.get("scope")})
    return answers
