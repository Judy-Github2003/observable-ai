"""Bounded deterministic chart constructor for GSC-01 (strictly valency-free).

Author: Antigravity (Gemini 4 Neon), 2026-12-03.
Reason: build NP, VP, and explicit clause candidates from POS categories and
general rules without querying legacy FRAMES or ValencyProvider.lookup. Preserves
top-k candidates, partial structures, candidate failures, budget/pruning counts,
deduplication receipts, and deterministic ordering for FDA-04A observability.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import product

from .adapter import stable_digest
from .polarity import analyze_predicate_polarity
from .rules import (
    BY_RHS,
    CLAUSE_COMMAS,
    LOC_PREPS,
    OUT_OF_SCOPE_CONJ,
    QUOTE_MARKS,
    RULE_BY_KEY,
    RULES_VERSION,
    leaf_options,
)

CONSTRUCTOR_VERSION = "gsc01.constructor.v1"
SYNTAX_VERSION = "gsc01.syntax.v1"
NON_ASSERTED_SCOPES = frozenset({"NEGATION", "VOLITION", "MODAL", "SCOPE_UNKNOWN"})
MAX_SIMPLE_CLAUSE_TOKENS = 16


@dataclass
class Node:
    cat: str
    kind: str
    rule: str
    head: int
    bounds: tuple
    children: tuple
    bindings: dict
    features: dict
    score: float

    def __post_init__(self):
        # Deterministic content-addressed ID based purely on structural identity.
        self.id = stable_digest([
            SYNTAX_VERSION,
            self.cat,
            self.kind,
            self.rule,
            self.head,
            list(self.bounds),
            [c.id for c in self.children],
            self.features,
        ])[:24]

    def export_node(self, tokens):
        left, right = self.bounds
        return {
            "id": self.id,
            "kind": self.kind,
            "category": self.cat,
            "rule": self.rule,
            "head": self.head,
            "token_range": [left, right],
            "span": [tokens[left]["span"][0], tokens[right - 1]["span"][1]],
            "children": [c.id for c in self.children],
            "bindings": {role: child.id for role, child in self.bindings.items()},
            "features": dict(self.features),
        }


def _leaf_node(index, option):
    cat, pos, score, feat = option
    return Node(
        cat=cat,
        kind="TOKEN",
        rule="token",
        head=index,
        bounds=(index, index + 1),
        children=(),
        bindings={},
        features=feat | {"pos": pos},
        score=score,
    )


def _walk_nodes(root):
    nodes = {}
    edges = []

    def visit(node):
        if node.id in nodes:
            return
        nodes[node.id] = node
        role_by_child = {}
        for role, child in node.bindings.items():
            role_by_child.setdefault(child.id, role)
        for child in node.children:
            edges.append({
                "source": node.id,
                "target": child.id,
                "relation": role_by_child.get(child.id, "child"),
            })
            visit(child)

    visit(root)
    return nodes, edges


def _collect_token_pos(root, n_tokens):
    pos = [None] * n_tokens

    def visit(node):
        if not node.children:
            pos[node.head] = node.features.get("pos")
        for c in node.children:
            visit(c)

    visit(root)
    return pos


def export_syntax(root, tokens, *, status="UNVERIFIED_CANDIDATE"):
    """Serialize a Node tree into explicit syntax_candidate format (distinct from verified syntax)."""
    nodes_map, edges = _walk_nodes(root)
    ordered_nodes = [node.export_node(tokens) for node in nodes_map.values()]
    rule_ids = sorted({n["rule"] for n in ordered_nodes if n["rule"] != "token"})
    left, right = root.bounds
    return {
        "version": SYNTAX_VERSION,
        "status": status,
        "root": root.id,
        "root_category": root.cat,
        "root_kind": root.kind,
        "token_range": [left, right],
        "span": [tokens[left]["span"][0], tokens[right - 1]["span"][1]],
        "coverage": list(range(left, right)),
        "full_coverage": left == 0 and right == len(tokens),
        "rule_ids": rule_ids,
        "token_pos": _collect_token_pos(root, len(tokens)),
        "nodes": ordered_nodes,
        "edges": edges,
    }


def _apply_rule(rule, kids, tokens):
    """Apply category-level structural guards (NEVER queries FRAMES or ValencyProvider)."""
    if tuple(k.cat for k in kids) != rule.rhs:
        return None, "CATEGORY_MISMATCH"
    key = rule.key
    head = kids[rule.head]
    bindings = dict(zip(rule.roles, kids))
    feat = dict(head.features)
    score = sum(k.score for k in kids) + rule.weight

    # --- NP guards ---
    if key == "gsc-np-atom":
        feat["np_atomic"] = True
        feat["noun_attr_depth"] = 0
        feat["has_det"] = False
        feat["has_qty"] = False
        feat["has_owner"] = False
        feat["has_loc"] = bool(head.features.get("location"))
    elif key == "gsc-np-det":
        dp, np = kids
        if np.features.get("has_det") or np.features.get("has_owner") or np.features.get("is_pron") or np.features.get("is_propn"):
            return None, "DUPLICATE_OR_INVALID_DET"
        feat["has_det"] = True
        feat["np_atomic"] = False
    elif key == "gsc-np-qty":
        qp, np = kids
        if np.features.get("has_qty") or np.features.get("has_det") or np.features.get("has_owner") or np.features.get("is_pron") or np.features.get("is_propn"):
            return None, "DUPLICATE_OR_INVALID_QTY"
        feat["has_qty"] = True
        feat["np_atomic"] = False
    elif key == "gsc-ap-deg-adj":
        deg, adj = kids
        if adj.features.get("has_degree"):
            return None, "DUPLICATE_DEGREE"
        feat["has_degree"] = True
        if deg.features.get("negated_degree"):
            feat["negated_degree"] = deg.features["negated_degree"]
    elif key == "gsc-np-adj-de":
        apd, np = kids
        if np.features.get("is_pron") or np.features.get("is_propn"):
            return None, "PRON_PROPN_NO_ATTR"
        feat["np_atomic"] = False
    elif key == "gsc-np-adj-bare":
        adj, np = kids
        if np.features.get("is_pron") or np.features.get("is_propn") or np.features.get("has_det") or np.features.get("has_owner") or np.features.get("has_qty"):
            return None, "INVALID_BARE_ADJ_TARGET"
        if adj.features.get("has_degree"):
            return None, "DEG_ADJ_REQUIRES_DE_OR_PRED"
        # Do not let a clearly verb-dominant word hijack bare prenominal ADJ position.
        tok = tokens[adj.head]
        if adj.features.get("verb_competing") and tok.get("pos_contextual") == "VERB" and tok.get("pos_forced") != "ADJ":
            return None, "VERB_DOMINANT_NO_BARE_ATTR"
        feat["np_atomic"] = False
    elif key == "gsc-owner-de":
        np, _de = kids
        if np.features.get("is_coord"):
            return None, "COORD_OWNER_OUT_OF_SCOPE"
        feat["possessor_node"] = np.id
    elif key == "gsc-np-owner":
        own, np = kids
        if np.features.get("has_owner") or np.features.get("is_pron"):
            return None, "DUPLICATE_OWNER_OR_PRON"
        feat["has_owner"] = True
        feat["np_atomic"] = False
    elif key == "gsc-np-noun-attr":
        left_n, right_np = kids
        # Only bare common NOUN + common NOUN (max depth 1); prevents O-S merging like 苹果 小王 or 床前 明月.
        if (left_n.features.get("is_pron") or left_n.features.get("is_propn")
                or left_n.features.get("location") or left_n.features.get("is_person")):
            return None, "LEFT_NOT_BARE_COMMON_NOUN"
        if (right_np.features.get("is_pron") or right_np.features.get("is_propn")
                or right_np.features.get("has_det") or right_np.features.get("has_owner")
                or right_np.features.get("has_qty") or right_np.features.get("noun_attr_depth", 0) >= 1):
            return None, "RIGHT_NOT_SIMPLE_COMMON_NOUN"
        feat["noun_attr_depth"] = right_np.features.get("noun_attr_depth", 0) + 1
        feat["np_atomic"] = False
    elif key == "gsc-np-loc":
        np, loc = kids
        if np.features.get("has_loc") or np.features.get("is_pron"):
            return None, "DUPLICATE_LOC_OR_PRON"
        feat["location"] = True
        feat["has_loc"] = True
        feat["np_atomic"] = False
    elif key == "gsc-np-coord":
        left_j, right_np = kids
        feat["is_coord"] = True
        feat["location"] = bool(left_j.children[0].features.get("location") and right_np.features.get("location"))

    # --- PP guards ---
    elif key == "gsc-pp-prep-np":
        prep, _np = kids
        feat["prep_surface"] = prep.features.get("prep_surface", tokens[prep.head]["surface"])
        feat["is_loc_prep"] = bool(prep.features.get("is_loc_prep"))

    # --- Predicate core guards ---
    elif key == "gsc-v-verb":
        feat = {
            "pos": head.features.get("pos", "VERB"),
            "pred_type": "VERB",
            "voice": "ACTIVE",
            "polarity": head.features.get("polarity"),
            "is_aux_verb": bool(head.features.get("is_aux_verb")),
            "has_aspect": False,
            "has_negation": bool(head.features.get("polarity") and head.features["polarity"].get("status") == "NEGATED"),
            "has_volition": False,
            "has_modal": False,
            "has_degree": False,
            "has_post_pp": False,
        }
    elif key == "gsc-v-adj":
        # Guard: if a word is strongly contextual NOUN (e.g. 光) or VERB without ADJ support,
        # avoid spurious ADJ-predicate readings when better verb/noun structure exists.
        pol = head.features.get("polarity")
        feat = {
            "pos": head.features.get("pos", "ADJ"),
            "pred_type": "ADJ",
            "voice": "ACTIVE",
            "polarity": pol,
            "has_aspect": False,
            "has_negation": bool(pol and pol.get("status") == "NEGATED"),
            "has_volition": False,
            "has_modal": False,
            "has_degree": bool(head.features.get("has_degree")),
            "negated_degree": head.features.get("negated_degree"),
            "has_post_pp": False,
        }
        if head.features.get("negated_degree"):
            feat["has_negation"] = True
    elif key == "gsc-v-aspect":
        v, _asp = kids
        if v.features.get("pred_type") != "VERB" or v.features.get("has_aspect") or v.features.get("has_post_pp"):
            return None, "INVALID_OR_DUPLICATE_ASPECT"
        feat["has_aspect"] = True
    elif key in {"gsc-v-neg", "gsc-cop-neg", "gsc-exv-neg"}:
        neg, v = kids
        if v.features.get("has_negation"):
            return None, "DUPLICATE_NEGATION"
        feat["has_negation"] = True
        feat["explicit_negator"] = tokens[neg.head]["surface"]
    elif key in {"gsc-v-vol", "gsc-exv-vol"}:
        _vol, v = kids
        if key == "gsc-v-vol" and v.features.get("pred_type") != "VERB":
            return None, "VOLITION_REQUIRES_VERB"
        if v.features.get("has_volition"):
            return None, "DUPLICATE_VOLITION"
        feat["has_volition"] = True
    elif key in {"gsc-v-mod", "gsc-cop-mod", "gsc-exv-mod"}:
        _mod, v = kids
        if v.features.get("has_modal"):
            return None, "DUPLICATE_MODAL"
        feat["has_modal"] = True
    elif key == "gsc-v-negmod":
        nm, v = kids
        if v.features.get("has_negation") or v.features.get("has_modal") or v.features.get("has_volition"):
            return None, "DUPLICATE_NEGMOD"
        feat["has_negation"] = True
        info = nm.features.get("negated_modal") or {}
        if "VOLITION" in info.get("scopes", ()):
            feat["has_volition"] = True
        if "MODAL" in info.get("scopes", ()):
            feat["has_modal"] = True
    elif key == "gsc-v-deg":
        deg, v = kids
        if v.features.get("has_degree"):
            return None, "DUPLICATE_DEGREE"
        # Degree adverbs primarily modify ADJ predicates (or mental/modal verbs, not ordinary action verbs with aspect).
        if v.features.get("pred_type") != "ADJ" and v.features.get("has_aspect"):
            return None, "DEGREE_ON_ASPECT_VERB"
        if v.features.get("pred_type") != "ADJ":
            score -= 0.25
        feat["has_degree"] = True
        if deg.features.get("negated_degree"):
            if v.features.get("has_negation"):
                return None, "DUPLICATE_NEGATION_VIA_DEGREE"
            feat["has_negation"] = True
            feat["negated_degree"] = deg.features["negated_degree"]
    elif key in {"gsc-v-advp", "gsc-v-manner-adj"}:
        _m, v = kids
        if v.features.get("pred_type") != "VERB":
            return None, "MANNER_REQUIRES_VERB"
    elif key == "gsc-v-pp-pre":
        _pp, v = kids
        if v.features.get("pred_type") != "VERB":
            return None, "PP_REQUIRES_VERB"
    elif key == "gsc-v-pp-post":
        v, pp = kids
        if v.features.get("pred_type") != "VERB" or not pp.features.get("is_loc_prep") or v.features.get("has_post_pp"):
            return None, "POST_PP_REQUIRES_LOC_PREP"
        feat["has_post_pp"] = True
    elif key == "gsc-cop-base":
        feat = {
            "pos": head.features.get("pos", "VERB"),
            "pred_type": "COPULA",
            "voice": "ACTIVE",
            "polarity": head.features.get("polarity"),
            "has_negation": bool(head.features.get("inherent_negation")),
            "has_modal": False,
        }
    elif key == "gsc-exv-base":
        feat = {
            "pos": head.features.get("pos", "VERB"),
            "pred_type": "EXIST_OR_POSS",
            "voice": "ACTIVE",
            "polarity": head.features.get("polarity"),
            "has_negation": bool(head.features.get("inherent_negation")),
            "has_modal": False,
            "has_volition": False,
        }

    # --- VP guards (STRICTLY VALENCY-FREE) ---
    elif key == "gsc-vp-obj":
        v, _obj = kids
        if v.features.get("pred_type") != "VERB" or v.features.get("has_post_pp"):
            return None, "OBJECT_REQUIRES_ACTIVE_VERB"
        feat["clause_kind"] = "TRANSITIVE"
        feat["voice"] = "ACTIVE"
    elif key == "gsc-vp-cop":
        feat["clause_kind"] = "COPULA"
        feat["voice"] = "ACTIVE"
    elif key == "gsc-vp-exist":
        feat["clause_kind"] = "EXIST_OR_POSS"
        feat["voice"] = "ACTIVE"
    elif key == "gsc-vp-pp-post":
        vp, pp = kids
        if vp.features.get("voice") != "ACTIVE" or not pp.features.get("is_loc_prep") or vp.features.get("has_post_pp"):
            return None, "VP_POST_PP_REQUIRES_LOC"
        feat["has_post_pp"] = True
    elif key == "gsc-vp-ba":
        ba_np, v = kids
        if v.features.get("pred_type") != "VERB":
            return None, "BA_REQUIRES_VERB"
        feat["clause_kind"] = "TRANSITIVE"
        feat["voice"] = "BA"
        bindings["object"] = ba_np.bindings["theme"]
    elif key == "gsc-vp-bei-agent":
        bei_np, v = kids
        if v.features.get("pred_type") != "VERB":
            return None, "BEI_REQUIRES_VERB"
        feat["clause_kind"] = "TRANSITIVE"
        feat["voice"] = "PASSIVE"
        bindings["agent"] = bei_np.bindings["agent"]
    elif key == "gsc-vp-bei-bare":
        _bei, v = kids
        if v.features.get("pred_type") != "VERB":
            return None, "BEI_REQUIRES_VERB"
        feat["clause_kind"] = "TRANSITIVE"
        feat["voice"] = "PASSIVE"
    elif key.startswith("gsc-vp-voice-"):
        _pre, vp = kids
        # Only attach VP-level prefix onto BA/PASSIVE VPs to prevent spurious ambiguity on active SVO.
        if vp.features.get("voice") not in {"BA", "PASSIVE"}:
            return None, "VOICE_PREFIX_ONLY_ON_BA_OR_PASSIVE"
        if key == "gsc-vp-voice-neg":
            if vp.features.get("has_negation"):
                return None, "DUPLICATE_NEGATION"
            feat["has_negation"] = True
        elif key == "gsc-vp-voice-mod":
            if vp.features.get("has_modal"):
                return None, "DUPLICATE_MODAL"
            feat["has_modal"] = True
        elif key == "gsc-vp-voice-vol":
            if vp.features.get("has_volition"):
                return None, "DUPLICATE_VOLITION"
            feat["has_volition"] = True

    # --- Clause guards ---
    elif key == "gsc-clause-svo":
        subj, vp = kids
        ck = vp.features.get("clause_kind", "TRANSITIVE")
        if ck == "EXIST_OR_POSS":
            ck = "EXISTENTIAL" if subj.features.get("location") else "POSSESSIVE"
        feat["clause_kind"] = ck
        feat["voice"] = vp.features.get("voice", "ACTIVE")
        feat["punctuated"] = False
        feat["has_front_time"] = False
        feat["has_front_pp"] = False
    elif key == "gsc-clause-sv":
        subj, v = kids
        if v.features.get("is_aux_verb"):
            # Auxiliary-primary verbs like 想/能/会/应该 cannot form bare intransitive clauses without an object or VP.
            return None, "BARE_AUX_NO_INTRANSITIVE"
        ck = "PROPERTY" if v.features.get("pred_type") == "ADJ" else "INTRANSITIVE"
        feat["clause_kind"] = ck
        feat["voice"] = "ACTIVE"
        feat["punctuated"] = False
        feat["has_front_time"] = False
        feat["has_front_pp"] = False
    elif key == "gsc-clause-time-front":
        _tm, cl = kids
        if cl.features.get("has_front_time") or cl.features.get("punctuated"):
            return None, "DUPLICATE_FRONT_TIME"
        feat["has_front_time"] = True
    elif key == "gsc-clause-pp-front":
        pp, cl = kids
        if cl.features.get("has_front_pp") or cl.features.get("punctuated") or not pp.features.get("is_loc_prep"):
            return None, "INVALID_FRONT_PP"
        feat["has_front_pp"] = True
    elif key == "gsc-clause-end":
        cl, _end = kids
        if cl.features.get("punctuated"):
            return None, "DUPLICATE_END_PUNCT"
        feat["punctuated"] = True

    node = Node(
        cat=rule.lhs,
        kind=rule.kind,
        rule=rule.key,
        head=head.head,
        bounds=(kids[0].bounds[0], kids[-1].bounds[1]),
        children=tuple(kids),
        bindings=bindings,
        features=feat,
        score=round(score, 6),
    )
    return node, None


def _span_text(tokens, left, right):
    return "".join(tokens[i]["surface"] for i in range(left, right))


def _make_mention(node, tokens):
    idx = node.head
    tok = tokens[idx]
    l, r = node.bounds
    return {
        "node_id": node.id,
        "head": tok["surface"],
        "text": _span_text(tokens, l, r),
        "span": [tokens[l]["span"][0], tokens[r - 1]["span"][1]],
        "head_span": list(tok["span"]),
        "head_index": idx,
        "lexeme_id": tok.get("lexeme_id"),
        "sense_candidates": list(tok.get("sense_refs", ())),
        "semantic_types": list(tok.get("semantic_types", ())),
        "syntax_rule": node.rule,
    }


def _extract_np_modifiers(np_node, tokens, modifiers):
    """Walk an NP tree and attach all nominal modifiers to the NP head surface."""
    head_surface = tokens[np_node.head]["surface"]
    head_span = list(tokens[np_node.head]["span"])

    def walk(node):
        rule = node.rule
        if rule == "gsc-np-owner":
            own = node.bindings["possessor"]  # OWN -> NP DE
            poss_np = own.bindings["possessor"]
            l, r = poss_np.bounds
            modifiers.append({
                "target": np_node.id,
                "target_head": head_surface,
                "target_span": head_span,
                "kind": "POSSESSOR",
                "value": _span_text(tokens, l, r),
                "source_spans": [[tokens[l]["span"][0], tokens[r - 1]["span"][1]]],
                "source_node": poss_np.id,
                "rule_id": rule,
            })
            # Also recurse into possessor NP if it has its own modifiers (e.g. 这台机器的控制器)
            _extract_np_modifiers(poss_np, tokens, modifiers)
            walk(node.bindings["head"])
        elif rule == "gsc-np-adj-de":
            apd = node.bindings["attribute"]  # APD -> ADJ DE
            adj = apd.bindings["adj"]
            l, r = adj.bounds
            modifiers.append({
                "target": np_node.id,
                "target_head": head_surface,
                "target_span": head_span,
                "kind": "ATTRIBUTE",
                "value": _span_text(tokens, l, r),
                "source_spans": [[tokens[l]["span"][0], tokens[r - 1]["span"][1]]],
                "source_node": adj.id,
                "rule_id": rule,
            })
            walk(node.bindings["head"])
        elif rule in {"gsc-np-adj-bare", "gsc-np-noun-attr"}:
            mod = node.bindings["attribute"]
            l, r = mod.bounds
            modifiers.append({
                "target": np_node.id,
                "target_head": head_surface,
                "target_span": head_span,
                "kind": "ATTRIBUTE",
                "value": _span_text(tokens, l, r),
                "source_spans": [[tokens[l]["span"][0], tokens[r - 1]["span"][1]]],
                "source_node": mod.id,
                "rule_id": rule,
            })
            walk(node.bindings["head"])
        elif rule == "gsc-np-qty":
            qp = node.bindings["quantity"]
            l, r = qp.bounds
            modifiers.append({
                "target": np_node.id,
                "target_head": head_surface,
                "target_span": head_span,
                "kind": "QUANTITY",
                "value": _span_text(tokens, l, r),
                "source_spans": [[tokens[l]["span"][0], tokens[r - 1]["span"][1]]],
                "source_node": qp.id,
                "rule_id": rule,
            })
            walk(node.bindings["head"])
        elif rule == "gsc-np-det":
            dp = node.bindings["demonstrative"]
            l, r = dp.bounds
            modifiers.append({
                "target": np_node.id,
                "target_head": head_surface,
                "target_span": head_span,
                "kind": "DEMONSTRATIVE",
                "value": _span_text(tokens, l, r),
                "source_spans": [[tokens[l]["span"][0], tokens[r - 1]["span"][1]]],
                "source_node": dp.id,
                "rule_id": rule,
            })
            walk(node.bindings["head"])
        elif rule == "gsc-np-loc":
            walk(node.bindings["head"])
        elif rule == "gsc-np-coord":
            walk(node.bindings["left"].bindings["left"])
            _extract_np_modifiers(node.bindings["right"], tokens, modifiers)

    walk(np_node)


def extract_structure(root, tokens, *, stem_lookup=None):
    """Extract core, modifiers, and explicit non-asserted scopes from a syntax Node.

    Strictly descriptive: verified_fact is always False, zero world writes, zero Def calls.
    """
    modifiers = []
    scopes = []
    scope_seen = set()

    def add_scope(kind, target_id, span, evidence):
        key = (kind, target_id)
        if key in scope_seen:
            return
        scope_seen.add(key)
        scopes.append({
            "id": f"scope:{target_id}:{kind.lower()}",
            "kind": kind,
            "target": target_id,
            "source_spans": [list(span)],
            "commitment": "non_asserted" if kind in NON_ASSERTED_SCOPES else "textual_assertion",
            "verified_fact": False,
            "evidence": evidence,
        })

    if root.cat != "CLAUSE":
        if root.cat == "NP":
            _extract_np_modifiers(root, tokens, modifiers)
        return None, modifiers, scopes

    # Unwrap clause-level wrappers (END punct, clause-initial TIME/PP).
    front_mods = []
    clause = root
    while clause.rule in {"gsc-clause-end", "gsc-clause-time-front", "gsc-clause-pp-front"}:
        if clause.rule == "gsc-clause-time-front":
            front_mods.append(("TIME", clause.bindings["time"], clause.rule))
        elif clause.rule == "gsc-clause-pp-front":
            front_mods.append(("PP", clause.bindings["pp"], clause.rule))
        clause = clause.bindings["clause"]

    subj_node = clause.bindings["subject"]
    _extract_np_modifiers(subj_node, tokens, modifiers)

    voice = clause.features.get("voice", "ACTIVE")
    clause_kind = clause.features.get("clause_kind", "INTRANSITIVE")
    obj_nodes = []
    agent_node = None
    vp_mods = []

    if clause.rule == "gsc-clause-svo":
        vp = clause.bindings["vp"]
        # Unwrap VP wrappers (voice prefixes, post-object PP)
        while vp.rule in {
            "gsc-vp-pp-post", "gsc-vp-voice-neg", "gsc-vp-voice-time",
            "gsc-vp-voice-mod", "gsc-vp-voice-vol", "gsc-vp-voice-adv",
        }:
            if vp.rule == "gsc-vp-pp-post":
                vp_mods.append(("PP", vp.bindings["pp"], vp.rule))
                vp = vp.bindings["vp"]
            elif vp.rule == "gsc-vp-voice-neg":
                vp_mods.append(("NEG", vp.bindings["negation"], vp.rule))
                vp = vp.bindings["vp"]
            elif vp.rule == "gsc-vp-voice-time":
                vp_mods.append(("TIME", vp.bindings["time"], vp.rule))
                vp = vp.bindings["vp"]
            elif vp.rule == "gsc-vp-voice-mod":
                vp_mods.append(("MOD", vp.bindings["modal"], vp.rule))
                vp = vp.bindings["vp"]
            elif vp.rule == "gsc-vp-voice-vol":
                vp_mods.append(("VOL", vp.bindings["volition"], vp.rule))
                vp = vp.bindings["vp"]
            elif vp.rule == "gsc-vp-voice-adv":
                vp_mods.append(("ADV", vp.bindings["adverbial"], vp.rule))
                vp = vp.bindings["vp"]

        pred_node = vp.bindings["predicate"]
        if "object" in vp.bindings:
            obj_nodes.append(vp.bindings["object"])
        if "agent" in vp.bindings:
            agent_node = vp.bindings["agent"]
            _extract_np_modifiers(agent_node, tokens, modifiers)
        for ob in obj_nodes:
            _extract_np_modifiers(ob, tokens, modifiers)
    else:
        pred_node = clause.bindings["predicate"]

    pred_surface = tokens[pred_node.head]["surface"]
    pred_span = list(tokens[pred_node.head]["span"])
    clause_span = [tokens[root.bounds[0]]["span"][0], tokens[root.bounds[1] - 1]["span"][1]]

    def emit_pp_mod(pp_node, rule_id):
        prep_s = pp_node.features.get("prep_surface", "")
        l, r = pp_node.bounds
        if prep_s in LOC_PREPS:
            mkind = "LOCATION"
        elif prep_s in {"用", "按", "按照", "通过", "根据"}:
            mkind = "MANNER"
        else:
            mkind = "ADVERBIAL"
        modifiers.append({
            "target": pred_node.id,
            "target_head": pred_surface,
            "target_span": pred_span,
            "kind": mkind,
            "value": _span_text(tokens, l, r),
            "source_spans": [[tokens[l]["span"][0], tokens[r - 1]["span"][1]]],
            "source_node": pp_node.id,
            "rule_id": rule_id,
        })
        # Extract modifiers inside the PP's complement NP (e.g. 在新图书馆)
        if "np" in pp_node.bindings:
            _extract_np_modifiers(pp_node.bindings["np"], tokens, modifiers)

    for tag, mnode, r_id in front_mods:
        if tag == "TIME":
            l, r = mnode.bounds
            modifiers.append({
                "target": pred_node.id, "target_head": pred_surface, "target_span": pred_span,
                "kind": "TIME", "value": _span_text(tokens, l, r),
                "source_spans": [[tokens[l]["span"][0], tokens[r - 1]["span"][1]]],
                "source_node": mnode.id, "rule_id": r_id,
            })
        elif tag == "PP":
            emit_pp_mod(mnode, r_id)

    for tag, mnode, r_id in vp_mods:
        l, r = mnode.bounds
        mspan = [tokens[l]["span"][0], tokens[r - 1]["span"][1]]
        if tag == "PP":
            emit_pp_mod(mnode, r_id)
        elif tag == "NEG":
            add_scope("NEGATION", clause.id, mspan, {"rule": r_id, "token": tokens[mnode.head]["surface"]})
        elif tag == "VOL":
            add_scope("VOLITION", clause.id, mspan, {"rule": r_id, "token": tokens[mnode.head]["surface"]})
        elif tag == "MOD":
            add_scope("MODAL", clause.id, mspan, {"rule": r_id, "token": tokens[mnode.head]["surface"]})
        elif tag == "TIME":
            modifiers.append({
                "target": pred_node.id, "target_head": pred_surface, "target_span": pred_span,
                "kind": "TIME", "value": _span_text(tokens, l, r),
                "source_spans": [mspan], "source_node": mnode.id, "rule_id": r_id,
            })
        elif tag == "ADV":
            modifiers.append({
                "target": pred_node.id, "target_head": pred_surface, "target_span": pred_span,
                "kind": "ADVERBIAL", "value": _span_text(tokens, l, r),
                "source_spans": [mspan], "source_node": mnode.id, "rule_id": r_id,
            })

    # Walk predicate spine to collect predicate modifiers & scopes.
    cur = pred_node
    while cur.children:
        r_id = cur.rule
        if r_id in {"gsc-v-neg", "gsc-cop-neg", "gsc-exv-neg"}:
            n = cur.bindings["negation"]
            add_scope("NEGATION", clause.id, [tokens[n.bounds[0]]["span"][0], tokens[n.bounds[1] - 1]["span"][1]],
                      {"rule": r_id, "token": tokens[n.head]["surface"]})
            cur = cur.bindings["head"]
        elif r_id in {"gsc-v-vol", "gsc-exv-vol"}:
            v = cur.bindings["volition"]
            add_scope("VOLITION", clause.id, [tokens[v.bounds[0]]["span"][0], tokens[v.bounds[1] - 1]["span"][1]],
                      {"rule": r_id, "token": tokens[v.head]["surface"]})
            cur = cur.bindings["head"]
        elif r_id in {"gsc-v-mod", "gsc-cop-mod", "gsc-exv-mod"}:
            m = cur.bindings["modal"]
            add_scope("MODAL", clause.id, [tokens[m.bounds[0]]["span"][0], tokens[m.bounds[1] - 1]["span"][1]],
                      {"rule": r_id, "token": tokens[m.head]["surface"]})
            cur = cur.bindings["head"]
        elif r_id == "gsc-v-negmod":
            nm = cur.bindings["negmod"]
            nm_span = [tokens[nm.bounds[0]]["span"][0], tokens[nm.bounds[1] - 1]["span"][1]]
            info = nm.features.get("negated_modal") or {}
            for sk in info.get("scopes", ("NEGATION",)):
                add_scope(sk, clause.id, nm_span, {"rule": r_id, "token": tokens[nm.head]["surface"], "detail": info})
            cur = cur.bindings["head"]
        elif r_id in {"gsc-v-time", "gsc-cop-time", "gsc-exv-time"}:
            tm = cur.bindings["time"]
            l, r = tm.bounds
            modifiers.append({
                "target": pred_node.id, "target_head": pred_surface, "target_span": pred_span,
                "kind": "TIME", "value": _span_text(tokens, l, r),
                "source_spans": [[tokens[l]["span"][0], tokens[r - 1]["span"][1]]],
                "source_node": tm.id, "rule_id": r_id,
            })
            cur = cur.bindings["head"]
        elif r_id in {"gsc-v-deg", "gsc-ap-deg-adj"}:
            deg = cur.bindings["degree"]
            l, r = deg.bounds
            dspan = [tokens[l]["span"][0], tokens[r - 1]["span"][1]]
            modifiers.append({
                "target": pred_node.id, "target_head": pred_surface, "target_span": pred_span,
                "kind": "DEGREE", "value": _span_text(tokens, l, r),
                "source_spans": [dspan], "source_node": deg.id, "rule_id": r_id,
            })
            if deg.features.get("negated_degree"):
                add_scope("NEGATION", clause.id, dspan, {"rule": r_id, "detail": deg.features["negated_degree"]})
            cur = cur.bindings["head"]
        elif r_id == "gsc-v-advp":
            advp = cur.bindings["manner"]  # ADVP -> (ADJ|ADV) DEADV
            inner = advp.bindings["head"]
            l, r = inner.bounds
            modifiers.append({
                "target": pred_node.id, "target_head": pred_surface, "target_span": pred_span,
                "kind": "MANNER", "value": _span_text(tokens, l, r),
                "source_spans": [[tokens[l]["span"][0], tokens[r - 1]["span"][1]]],
                "source_node": inner.id, "rule_id": r_id,
            })
            cur = cur.bindings["head"]
        elif r_id == "gsc-v-manner-adj":
            m = cur.bindings["manner"]
            l, r = m.bounds
            modifiers.append({
                "target": pred_node.id, "target_head": pred_surface, "target_span": pred_span,
                "kind": "MANNER", "value": _span_text(tokens, l, r),
                "source_spans": [[tokens[l]["span"][0], tokens[r - 1]["span"][1]]],
                "source_node": m.id, "rule_id": r_id,
            })
            cur = cur.bindings["head"]
        elif r_id in {"gsc-v-adv", "gsc-cop-adv", "gsc-exv-adv"}:
            a = cur.bindings["adverbial"]
            l, r = a.bounds
            modifiers.append({
                "target": pred_node.id, "target_head": pred_surface, "target_span": pred_span,
                "kind": "ADVERBIAL", "value": _span_text(tokens, l, r),
                "source_spans": [[tokens[l]["span"][0], tokens[r - 1]["span"][1]]],
                "source_node": a.id, "rule_id": r_id,
            })
            cur = cur.bindings["head"]
        elif r_id in {"gsc-v-pp-pre", "gsc-v-pp-post"}:
            emit_pp_mod(cur.bindings["pp"], r_id)
            cur = cur.bindings["head"]
        elif r_id == "gsc-v-aspect":
            cur = cur.bindings["head"]
        elif r_id in {"gsc-v-verb", "gsc-v-adj", "gsc-cop-base", "gsc-exv-base"}:
            cur = cur.bindings["head"]
        else:
            break

    # Check lexical/morphological polarity on the predicate leaf itself (e.g., 不牢靠, 不是, 没有).
    pol = cur.features.get("polarity")
    if pol is None:
        pol = analyze_predicate_polarity(pred_surface, cur.features.get("pos", "VERB"), stem_lookup=stem_lookup)
    if pol is not None:
        if pol.get("status") == "NEGATED":
            add_scope("NEGATION", clause.id, pred_span, pol.get("evidence", {}))
        elif pol.get("status") == "SCOPE_UNKNOWN":
            add_scope("SCOPE_UNKNOWN", clause.id, pred_span, pol.get("evidence", {}))

    if not scopes:
        add_scope("ASSERTED", clause.id, clause_span, {"rule": "default_overt_clause_without_non_asserted_cue"})

    non_asserted = [s["kind"] for s in scopes if s["kind"] in NON_ASSERTED_SCOPES]
    core = {
        "id": f"core:{clause.id}",
        "syntax_node": clause.id,
        "kind": clause_kind,
        "voice": voice,
        "subject": _make_mention(subj_node, tokens),
        "predicate": _make_mention(pred_node, tokens),
        "objects": [_make_mention(ob, tokens) for ob in obj_nodes],
        "agent": _make_mention(agent_node, tokens) if agent_node is not None else None,
        "source_spans": [clause_span],
        "scopes": [s["kind"] for s in scopes if s["kind"] != "ASSERTED"],
        "commitment": "non_asserted" if non_asserted else "textual_assertion",
        "verified_fact": False,
    }
    return core, modifiers, scopes


def _structural_dedup_key(node, core, modifiers):
    """Deduplicate distinct derivations that represent the exact same semantic core + modifier set."""
    if core is None:
        return (node.cat, node.bounds, node.head, node.rule)
    mod_sig = tuple(sorted((m["target_head"], m["kind"], m["value"]) for m in modifiers))
    return (
        "CLAUSE",
        core["kind"],
        core["voice"],
        core["subject"]["head_index"],
        core["predicate"]["head_index"],
        tuple(o["head_index"] for o in core["objects"]),
        core["agent"]["head_index"] if core.get("agent") else None,
        tuple(sorted(core["scopes"])),
        mod_sig,
    )


def _detect_out_of_scope(tokens):
    cues = []
    if len(tokens) > MAX_SIMPLE_CLAUSE_TOKENS:
        cues.append(f"TOKEN_LENGTH_EXCEEDS_{MAX_SIMPLE_CLAUSE_TOKENS}")
    surfaces = [t["surface"] for t in tokens]
    for w in surfaces:
        if w in OUT_OF_SCOPE_CONJ:
            cues.append(f"COMPLEX_CONJUNCTION:{w}")
        if w in QUOTE_MARKS:
            cues.append(f"QUOTE_MARK:{w}")
        if w in CLAUSE_COMMAS:
            cues.append(f"CLAUSE_COMMA:{w}")
    return list(dict.fromkeys(cues))


def construct(raw_text, tokens, *, budget=2048, width=8, top_k=5, disabled_rules=(),
              stem_lookup=None):
    """Run bounded deterministic chart construction over adapted SSE-02 tokens.

    Strictly valency-free: never accesses legacy FRAMES or ValencyProvider.
    Returns candidate_forest (bounded top-k), coverage/budget metrics, and raw
    construction trace events for FDA-04A.
    """
    disabled = frozenset(disabled_rules)
    n = len(tokens)
    out_of_scope_cues = _detect_out_of_scope(tokens)

    items = defaultdict(lambda: defaultdict(list))
    identities = set()
    counters = Counter()
    rule_applied = Counter()
    rule_rejections = Counter()
    disabled_hits = Counter()
    pruned_examples = []
    leaf_trace = []

    def offer(node):
        if node.id in identities:
            counters["node_duplicates_merged"] += 1
            return False
        identities.add(node.id)
        counters["nodes_generated"] += 1
        if node.rule != "token":
            rule_applied[node.rule] += 1
        bucket = items[node.bounds][node.cat]
        if len(bucket) >= width:
            counters["width_pruned"] += 1
            if (-node.score, node.id) >= (-bucket[-1].score, bucket[-1].id):
                if len(pruned_examples) < 16:
                    pruned_examples.append({"node_id": node.id, "rule": node.rule, "range": list(node.bounds),
                                            "score": node.score, "reason": "WIDTH_PRUNED_CANDIDATE"})
                return False
            evicted = bucket.pop()
            if len(pruned_examples) < 16:
                pruned_examples.append({"node_id": evicted.id, "rule": evicted.rule, "range": list(evicted.bounds),
                                        "score": evicted.score, "reason": "WIDTH_EVICTED"})
            counters["width_replaced"] += 1
        bucket.append(node)
        bucket.sort(key=lambda x: (-x.score, x.id))
        return True

    def propose(rule, kids):
        if counters["attempts"] >= budget:
            counters["budget_exhausted"] += 1
            return None
        counters["attempts"] += 1
        if rule.key in disabled:
            disabled_hits[rule.key] += 1
            rule_rejections[f"{rule.key}:DISABLED_RULE"] += 1
            return None
        node, reason = _apply_rule(rule, kids, tokens)
        if node is None:
            rule_rejections[f"{rule.key}:{reason}"] += 1
            return None
        return node if offer(node) else None

    def close_unary(span):
        agenda = [node for bucket in items[span].values() for node in bucket]
        for node in agenda:
            if counters["budget_exhausted"] > 0:
                return
            for rule in BY_RHS.get((node.cat,), ()):
                added = propose(rule, (node,))
                if added is not None:
                    agenda.append(added)

    # Phase 1: leaf initialization + unary closure
    for i, tok in enumerate(tokens):
        opts = leaf_options(tok, stem_lookup=stem_lookup)
        leaf_trace.append({
            "token_id": tok["id"],
            "index": i,
            "surface": tok["surface"],
            "span": tok["span"],
            "pos_candidates": tok.get("pos_candidates", []),
            "pos_contextual": tok.get("pos_contextual"),
            "pos_forced": tok.get("pos_forced"),
            "projected_leaves": [{"cat": o[0], "pos": o[1], "score": o[2]} for o in opts],
        })
        for opt in opts:
            offer(_leaf_node(i, opt))
        close_unary((i, i + 1))

    # Phase 2: bottom-up CKY binary combinations
    for size in range(2, n + 1):
        for left in range(n - size + 1):
            if counters["budget_exhausted"] > 0:
                break
            right = left + size
            for mid in range(left + 1, right):
                if counters["budget_exhausted"] > 0:
                    break
                left_cell = items.get((left, mid))
                right_cell = items.get((mid, right))
                if not left_cell or not right_cell:
                    continue
                for (lc, lnodes), (rc, rnodes) in product(left_cell.items(), right_cell.items()):
                    matching = BY_RHS.get((lc, rc))
                    if not matching:
                        continue
                    for rule in matching:
                        for ln in lnodes:
                            for rn in rnodes:
                                propose(rule, (ln, rn))
            close_unary((left, right))

    # Phase 3: collect spanning complete CLAUSE candidates; if a spanning NP strictly outscores
    # the top spanning CLAUSE (FDA-04A Repair R3: prevents secondary classical VERB tags on nouns
    # like 书 from turning a PHRASE_ONLY NP such as 桌子上的旧书 into a spurious clause), rank
    # the spanning NP first while preserving competing CLAUSE candidates in the forest!
    spanning_clauses = list(items.get((0, n), {}).get("CLAUSE", ()))
    spanning_clauses.sort(key=lambda x: (-x.score, x.id))
    spanning_np = list(items.get((0, n), {}).get("NP", ()))
    spanning_np.sort(key=lambda x: (-x.score, x.id))

    forest = []
    seen_sigs = set()
    forest_dups = 0

    def append_candidate(node, completeness, verdict):
        nonlocal forest_dups
        core, mods, scopes = extract_structure(node, tokens, stem_lookup=stem_lookup)
        sig = _structural_dedup_key(node, core, mods)
        if sig in seen_sigs:
            forest_dups += 1
            return
        seen_sigs.add(sig)
        syntax_cand = export_syntax(node, tokens, status="UNVERIFIED_CANDIDATE")
        forest.append({
            "candidate_id": "gsc01:cand:" + node.id,
            "completeness": completeness,
            "verdict": verdict,
            "score": node.score,
            "syntax_candidate": syntax_cand,
            "core": core,
            "modifiers": mods,
            "scopes": scopes,
        })

    if spanning_clauses and spanning_np and spanning_np[0].score > spanning_clauses[0].score + 0.15:
        # Spanning NP clearly outscores any clause hypothesis -> PHRASE_ONLY takes rank 1,
        # while competing clause candidates remain visible in the bounded top-k forest.
        append_candidate(spanning_np[0], "PARTIAL", "PHRASE_ONLY")
        for cl in spanning_clauses:
            if len(forest) >= top_k:
                break
            append_candidate(cl, "COMPLETE", "COMPLETE_CLAUSE")
    else:
        for cl in spanning_clauses:
            append_candidate(cl, "COMPLETE", "COMPLETE_CLAUSE")
            if len(forest) >= top_k:
                break

    # If no spanning complete clause was produced, explicitly retain partial structures!
    if not forest:
        spanning_vp = list(items.get((0, n), {}).get("VP", ()))
        spanning_v = list(items.get((0, n), {}).get("V", ()))
        if spanning_np:
            for node in spanning_np[:top_k]:
                append_candidate(node, "PARTIAL", "PHRASE_ONLY")
        elif spanning_vp or spanning_v:
            combined = sorted(spanning_vp + spanning_v, key=lambda x: (-x.score, x.id))
            for node in combined[:top_k]:
                append_candidate(node, "PARTIAL", "MISSING_SUBJECT")
        else:
            # Longest-coverage partial phrases for transparent failure forensics.
            partials = []
            for (l, r), cell in items.items():
                if r - l < 2 and n > 1:
                    continue
                for cat in ("CLAUSE", "VP", "NP", "PP", "V"):
                    for node in cell.get(cat, ()):
                        partials.append((r - l, node.score, node))
            partials.sort(key=lambda x: (-x[0], -x[1], x[2].id))
            default_verdict = "OUT_OF_SCOPE" if out_of_scope_cues else "ILL_FORMED"
            for _, _, node in partials:
                append_candidate(node, "PARTIAL", default_verdict)
                if len(forest) >= top_k:
                    break

    for rank_idx, cand in enumerate(forest, 1):
        cand["rank"] = rank_idx

    truncated = bool(counters["budget_exhausted"] > 0 or counters["width_pruned"] > 0 or len(spanning_clauses) > top_k)
    trunc_reasons = []
    if counters["budget_exhausted"] > 0:
        trunc_reasons.append("BUDGET_EXHAUSTED")
    if counters["width_pruned"] > 0:
        trunc_reasons.append("BEAM_WIDTH_PRUNED")
    if len(spanning_clauses) > top_k:
        trunc_reasons.append("TOP_K_CAPPED")

    top_coverage = forest[0]["syntax_candidate"]["coverage"] if forest else []
    coverage = {
        "token_count": n,
        "covered_tokens": len(top_coverage),
        "full_span_covered": bool(forest and forest[0]["syntax_candidate"]["full_coverage"]),
        "completeness": forest[0]["completeness"] if forest else "NONE",
        "complete_clause_candidates_total": len(spanning_clauses),
        "candidate_count_retained": len(forest),
        "top_k": top_k,
        "budget": budget,
        "width": width,
        "attempts": counters["attempts"],
        "nodes_generated": counters["nodes_generated"],
        "width_pruned": counters["width_pruned"],
        "width_replaced": counters["width_replaced"],
        "duplicates_merged": counters["node_duplicates_merged"] + forest_dups,
        "forest_duplicates_merged": forest_dups,
        "truncated": truncated,
        "truncation_reasons": trunc_reasons,
        "out_of_scope_cues": out_of_scope_cues,
    }

    trace = {
        "constructor_version": CONSTRUCTOR_VERSION,
        "rules_version": RULES_VERSION,
        "disabled_rules": sorted(disabled),
        "disabled_hits": dict(disabled_hits),
        "leaves": leaf_trace,
        "rule_applied_counts": dict(rule_applied),
        "rule_rejections": dict(rule_rejections.most_common(40)),
        "pruned_examples": pruned_examples,
        "spanning_clause_ids": [c.id for c in spanning_clauses[:top_k * 2]],
        "search_attempts": counters["attempts"],
    }

    return {
        "raw_text": raw_text,
        "candidate_forest": forest,
        "coverage": coverage,
        "trace": trace,
    }
