"""Independent Structural Validator for GSC-01 (no legacy valency _apply!).

Author: Antigravity (Gemini 4 Neon), 2026-12-03.
Reason: independently verify root, full token coverage, span alignment, child
partitioning, required structural slots, acyclicity, duplicate role bindings,
head bounds, modifier attachment, and explicit scope preservation. Used identically
on GSC-01 constructor candidates AND teacher-injected D / tampered D2 structures
with search_attempts == 0.
"""
from collections import Counter

from .polarity import (
    EXPLICIT_NEG_ADVS,
    INHERENT_NEG_VERBS,
    MODAL_WORDS,
    VOLITION_WORDS,
    analyze_contracted_modal,
    analyze_negated_degree,
    analyze_predicate_polarity,
)
from .rules import RULE_BY_KEY

VALIDATOR_VERSION = "gsc01.validator.v1"
SYNTAX_VERSION = "gsc01.syntax.v1"
VALID_MODIFIER_KINDS = frozenset({
    "POSSESSOR", "ATTRIBUTE", "QUANTITY", "DEMONSTRATIVE",
    "TIME", "MANNER", "LOCATION", "DEGREE", "ADVERBIAL",
})
NON_ASSERTED_SCOPES = frozenset({"NEGATION", "VOLITION", "MODAL", "SCOPE_UNKNOWN"})


def _check_required_slots(root_node, nodes_by_id, core):
    """Verify structural required slots without querying legacy valency."""
    issues = []
    if root_node["category"] != "CLAUSE":
        issues.append("ROOT_NOT_CLAUSE")
        return issues

    # Unwrap clause-level wrappers to find the core clause node.
    cur = root_node
    hops = 0
    while cur["rule"] in {"gsc-clause-end", "gsc-clause-time-front", "gsc-clause-pp-front"}:
        hops += 1
        if hops > 16:
            issues.append("CLAUSE_WRAPPER_CYCLE")
            return issues
        cid = cur["bindings"].get("clause")
        if cid not in nodes_by_id:
            issues.append("MISSING_WRAPPED_CLAUSE")
            return issues
        cur = nodes_by_id[cid]

    if "subject" not in cur["bindings"] or cur["bindings"]["subject"] not in nodes_by_id:
        issues.append("MISSING_SUBJECT_SLOT")
    else:
        subj = nodes_by_id[cur["bindings"]["subject"]]
        if subj["category"] != "NP":
            issues.append("SUBJECT_NOT_NP")

    clause_kind = cur.get("features", {}).get("clause_kind")
    voice = cur.get("features", {}).get("voice", "ACTIVE")

    if cur["rule"] == "gsc-clause-svo":
        vp_id = cur["bindings"].get("vp")
        if vp_id not in nodes_by_id:
            issues.append("MISSING_VP_SLOT")
        else:
            vp = nodes_by_id[vp_id]
            v_hops = 0
            while vp["rule"] in {
                "gsc-vp-pp-post", "gsc-vp-voice-neg", "gsc-vp-voice-time",
                "gsc-vp-voice-mod", "gsc-vp-voice-vol", "gsc-vp-voice-adv",
            }:
                v_hops += 1
                if v_hops > 16 or vp["bindings"].get("vp") not in nodes_by_id:
                    issues.append("MALFORMED_VP_WRAPPER")
                    return issues
                vp = nodes_by_id[vp["bindings"]["vp"]]
            if vp["bindings"].get("predicate") not in nodes_by_id:
                issues.append("MISSING_PREDICATE_SLOT")
            if voice in {"ACTIVE", "BA"} or clause_kind in {"COPULA", "EXISTENTIAL", "POSSESSIVE"}:
                obj_id = vp["bindings"].get("object")
                if obj_id not in nodes_by_id:
                    issues.append("MISSING_REQUIRED_OBJECT_SLOT")
                elif nodes_by_id[obj_id]["category"] != "NP":
                    issues.append("OBJECT_NOT_NP")
            if voice == "PASSIVE":
                has_bei = ("marker" in vp["bindings"] and vp["bindings"]["marker"] in nodes_by_id) or (
                    "agent_pp" in vp["bindings"] and vp["bindings"]["agent_pp"] in nodes_by_id
                )
                if not has_bei:
                    issues.append("PASSIVE_MISSING_BEI_MARKER")
    elif cur["rule"] == "gsc-clause-sv":
        pred_id = cur["bindings"].get("predicate")
        if pred_id not in nodes_by_id:
            issues.append("MISSING_PREDICATE_SLOT")
        if clause_kind in {"COPULA", "EXISTENTIAL", "POSSESSIVE"}:
            issues.append("COPULA_OR_EXISTENTIAL_MISSING_OBJECT")
    else:
        issues.append(f"UNSUPPORTED_CLAUSE_RULE:{cur['rule']}")

    # Check non-overlap & distinct bindings if core is supplied.
    if core is not None:
        subj_c = core.get("subject")
        pred_c = core.get("predicate")
        objs_c = core.get("objects") or []
        if not subj_c or not pred_c:
            issues.append("CORE_MISSING_SUBJECT_OR_PREDICATE")
        else:
            s_id = subj_c.get("node_id")
            p_id = pred_c.get("node_id")
            if s_id not in nodes_by_id or p_id not in nodes_by_id:
                issues.append("CORE_REFERENCES_UNKNOWN_NODE")
            elif s_id == p_id:
                issues.append("DUPLICATE_SUBJECT_PREDICATE_BINDING")
            s_span = tuple(subj_c.get("span") or ())
            p_span = tuple(pred_c.get("span") or ())
            if len(s_span) == 2 and len(p_span) == 2:
                if max(s_span[0], p_span[0]) < min(s_span[1], p_span[1]):
                    issues.append("OVERLAPPING_SUBJECT_PREDICATE_SPAN")
            seen_obj_ids = set()
            for ob in objs_c:
                o_id = ob.get("node_id")
                if o_id not in nodes_by_id:
                    issues.append("CORE_OBJECT_UNKNOWN_NODE")
                if o_id == s_id or o_id == p_id or o_id in seen_obj_ids:
                    issues.append("DUPLICATE_ROLE_BINDING")
                seen_obj_ids.add(o_id)
                o_span = tuple(ob.get("span") or ())
                if len(o_span) == 2 and len(s_span) == 2:
                    if max(o_span[0], s_span[0]) < min(o_span[1], s_span[1]):
                        issues.append("OVERLAPPING_SUBJECT_OBJECT_SPAN")
                if len(o_span) == 2 and len(p_span) == 2:
                    if max(o_span[0], p_span[0]) < min(o_span[1], p_span[1]):
                        issues.append("OVERLAPPING_PREDICATE_OBJECT_SPAN")
    return issues


def _check_explicit_scopes(tokens, nodes_by_id, root_node, scopes, *, stem_lookup=None):
    """Independently check that overt negation/volition/modal cues are NOT dropped."""
    issues = []
    scope_kinds = {s.get("kind") for s in (scopes or ()) if isinstance(s, dict)}
    for s in scopes or ():
        if s.get("verified_fact") is not False:
            issues.append("FORBIDDEN_VERIFIED_FACT_WRITE")
        if s.get("kind") in NON_ASSERTED_SCOPES and s.get("commitment") != "non_asserted":
            issues.append(f"NON_ASSERTED_SCOPE_MARKED_ASSERTED:{s.get('kind')}")

    # Scan predicate-side leaf nodes in the tree (ignoring nominal NP internals like 不锈钢!).
    nominal_leaf_indices = set()
    for node in nodes_by_id.values():
        if not node.get("children") and node.get("category") == "N":
            nominal_leaf_indices.add(node["head"])

    for node in nodes_by_id.values():
        if node.get("children"):
            continue
        idx = node["head"]
        if not (0 <= idx < len(tokens)):
            continue
        surf = tokens[idx]["surface"]
        cat = node["category"]
        pos = node.get("features", {}).get("pos", "")

        if cat == "NEG" or surf in EXPLICIT_NEG_ADVS:
            if "NEGATION" not in scope_kinds:
                issues.append(f"SCOPE_DROPPED:NEGATION:{surf}")
        elif cat == "VOL":
            if "VOLITION" not in scope_kinds:
                issues.append(f"SCOPE_DROPPED:VOLITION:{surf}")
        elif cat == "MOD":
            if "MODAL" not in scope_kinds:
                issues.append(f"SCOPE_DROPPED:MODAL:{surf}")
        elif cat == "NEGMOD":
            cm = analyze_contracted_modal(surf)
            if cm:
                for req in cm["scopes"]:
                    if req not in scope_kinds:
                        issues.append(f"SCOPE_DROPPED:{req}:{surf}")
        elif cat == "DEG" and analyze_negated_degree(surf, stem_lookup=stem_lookup) is not None:
            if "NEGATION" not in scope_kinds:
                issues.append(f"SCOPE_DROPPED:DEGREE_NEGATION:{surf}")
        elif cat in {"COP", "EXV"} and surf in INHERENT_NEG_VERBS:
            if "NEGATION" not in scope_kinds:
                issues.append(f"SCOPE_DROPPED:INHERENT_NEG:{surf}")
        elif cat in {"ADJ", "VERB"} and idx not in nominal_leaf_indices:
            pol = analyze_predicate_polarity(surf, pos or cat, stem_lookup=stem_lookup)
            if pol is not None:
                req = pol["scope"]
                if req not in scope_kinds:
                    issues.append(f"SCOPE_DROPPED:{req}:{surf}")

    # Safety check: if a lexicalized noun like 不锈钢 is the ONLY 不-word, ensure no false NEGATION?
    # (Not rejecting a sentence that also has real negation; only verifying overt cues aren't dropped.)
    return issues


def validate_structure(raw_text, tokens, syntax_obj, *, core=None, modifiers=None, scopes=None,
                       require_complete_clause=True, search_attempts=0, bypassed_search=False,
                       stem_lookup=None):
    """Independently verify a syntax_candidate or teacher-injected D/D2 structure.

    Never trusts constructor flags; replays every structural invariant from scratch.
    Does NOT call sse02.grammar._apply or ValencyProvider.
    """
    checks = {}
    issues = []

    if not isinstance(syntax_obj, dict) or not isinstance(syntax_obj.get("nodes"), list) or not tokens:
        return {
            "validator_version": VALIDATOR_VERSION,
            "valid": False,
            "verified_syntax": False,
            "verdict": "INVALID_OBJECT",
            "checks": {"well_formed_object": False},
            "issues": ["MALFORMED_SYNTAX_OBJECT"],
            "search_attempts_used": search_attempts,
            "bypassed_search": bypassed_search,
        }

    checks["version_match"] = syntax_obj.get("version") == SYNTAX_VERSION
    if not checks["version_match"]:
        issues.append("SYNTAX_VERSION_MISMATCH")

    nodes_list = syntax_obj["nodes"]
    nodes_by_id = {}
    dup_ids = []
    for n in nodes_list:
        nid = n.get("id")
        if not isinstance(nid, str) or not nid:
            issues.append("MISSING_NODE_ID")
            continue
        if nid in nodes_by_id:
            dup_ids.append(nid)
        nodes_by_id[nid] = n
    checks["unique_node_ids"] = not dup_ids and len(nodes_by_id) == len(nodes_list)
    if dup_ids:
        issues.append("DUPLICATE_NODE_ID")

    root_id = syntax_obj.get("root")
    checks["root_exists"] = root_id in nodes_by_id
    if not checks["root_exists"]:
        issues.append("ROOT_NOT_FOUND")
        return {
            "validator_version": VALIDATOR_VERSION,
            "valid": False,
            "verified_syntax": False,
            "verdict": "INVALID_STRUCTURE",
            "checks": checks,
            "issues": issues,
            "search_attempts_used": search_attempts,
            "bypassed_search": bypassed_search,
        }

    # DFS check: acyclicity, single parent (no child reuse), span alignment, child partition, head bounds, rule signature.
    visiting = set()
    visited = set()
    covered_leaves = []
    span_ok = True
    partition_ok = True
    head_ok = True
    rule_ok = True
    acyclic_ok = True

    def dfs(nid):
        nonlocal span_ok, partition_ok, head_ok, rule_ok, acyclic_ok
        if nid in visiting:
            acyclic_ok = False
            issues.append(f"CYCLE_DETECTED:{nid}")
            return None
        if nid in visited:
            acyclic_ok = False
            issues.append(f"REUSED_CHILD_NODE:{nid}")
            return None
        if nid not in nodes_by_id:
            issues.append(f"MISSING_CHILD_NODE:{nid}")
            return None
        visiting.add(nid)
        node = nodes_by_id[nid]
        tr = node.get("token_range")
        if (not isinstance(tr, list) or len(tr) != 2
                or any(type(x) is not int for x in tr)
                or not (0 <= tr[0] < tr[1] <= len(tokens))):
            span_ok = False
            issues.append(f"INVALID_TOKEN_RANGE:{nid}")
            visiting.remove(nid)
            visited.add(nid)
            return None
        l, r = tr
        expected_span = [tokens[l]["span"][0], tokens[r - 1]["span"][1]]
        if node.get("span") != expected_span:
            span_ok = False
            issues.append(f"SPAN_MISMATCH:{nid}")
        head = node.get("head")
        if type(head) is not int or not (l <= head < r):
            head_ok = False
            issues.append(f"HEAD_OUT_OF_BOUNDS:{nid}")

        children_ids = node.get("children") or []
        if not children_ids:
            if node.get("rule") != "token" or r != l + 1 or head != l:
                rule_ok = False
                issues.append(f"MALFORMED_LEAF:{nid}")
            covered_leaves.append(l)
        else:
            rule_key = node.get("rule")
            rule_spec = RULE_BY_KEY.get(rule_key)
            if rule_spec is None:
                rule_ok = False
                issues.append(f"UNKNOWN_RULE:{rule_key}")
            elif len(children_ids) != len(rule_spec.rhs) or node.get("category") != rule_spec.lhs:
                rule_ok = False
                issues.append(f"RULE_SIGNATURE_MISMATCH:{rule_key}")

            child_bounds = []
            child_cats = []
            for cid in children_ids:
                cb = dfs(cid)
                if cb is not None:
                    child_bounds.append(cb)
                    child_cats.append(nodes_by_id[cid]["category"])
            if len(child_bounds) == len(children_ids):
                if child_bounds[0][0] != l or child_bounds[-1][1] != r:
                    partition_ok = False
                    issues.append(f"CHILDREN_DO_NOT_COVER_PARENT:{nid}")
                for b1, b2 in zip(child_bounds, child_bounds[1:]):
                    if b1[1] != b2[0]:
                        partition_ok = False
                        issues.append(f"CHILDREN_GAP_OR_OVERLAP:{nid}")
                if rule_spec is not None:
                    if tuple(child_cats) != rule_spec.rhs:
                        rule_ok = False
                        issues.append(f"CHILD_CATEGORY_MISMATCH:{rule_key}")
                    # Verify head index falls inside the rule's designated head child!
                    hc_l, hc_r = child_bounds[rule_spec.head]
                    if type(head) is int and not (hc_l <= head < hc_r):
                        head_ok = False
                        issues.append(f"HEAD_NOT_IN_HEAD_CHILD:{nid}")
                    # Verify declared bindings point to existing nodes inside this tree.
                    for b_role, b_id in (node.get("bindings") or {}).items():
                        if b_id not in nodes_by_id:
                            issues.append(f"BROKEN_BINDING:{nid}:{b_role}")

        visiting.remove(nid)
        visited.add(nid)
        return (l, r)

    root_bounds = dfs(root_id)
    checks["acyclic_and_single_parent"] = acyclic_ok
    checks["span_alignment"] = span_ok
    checks["child_partition"] = partition_ok
    checks["head_bounds"] = head_ok
    checks["rule_signatures"] = rule_ok

    # Check orphan nodes (nodes present in list but unreachable from root).
    checks["no_orphan_nodes"] = len(visited) == len(nodes_by_id)
    if not checks["no_orphan_nodes"]:
        issues.append("ORPHAN_UNREACHABLE_NODES")

    # Check edges consistency against node children.
    expected_edges = Counter()
    for nid, node in nodes_by_id.items():
        role_by_c = {}
        for role, target in (node.get("bindings") or {}).items():
            role_by_c.setdefault(target, role)
        for cid in node.get("children") or ():
            expected_edges[(nid, cid, role_by_c.get(cid, "child"))] += 1
    supplied_edges = Counter(
        (e.get("source"), e.get("target"), e.get("relation"))
        for e in (syntax_obj.get("edges") or ())
        if isinstance(e, dict)
    )
    checks["edges_consistent"] = supplied_edges == expected_edges
    if not checks["edges_consistent"]:
        issues.append("EDGE_LIST_MISMATCH")

    # Check full token coverage.
    full_cov = sorted(covered_leaves) == list(range(len(tokens))) and root_bounds == (0, len(tokens))
    checks["full_token_coverage"] = full_cov
    if require_complete_clause and not full_cov:
        issues.append("INCOMPLETE_TOKEN_COVERAGE")

    # Check clause required slots and non-overlapping bindings.
    root_node = nodes_by_id[root_id]
    if require_complete_clause or root_node["category"] == "CLAUSE":
        slot_issues = _check_required_slots(root_node, nodes_by_id, core)
        checks["required_slots"] = not slot_issues
        issues.extend(slot_issues)
    else:
        checks["required_slots"] = True

    # Check modifier attachment validity.
    mod_issues = []
    text_len = len(raw_text)
    for m in modifiers or ():
        if m.get("kind") not in VALID_MODIFIER_KINDS:
            mod_issues.append(f"INVALID_MODIFIER_KIND:{m.get('kind')}")
        tid = m.get("target")
        if tid not in nodes_by_id:
            mod_issues.append(f"MODIFIER_TARGET_NOT_IN_TREE:{tid}")
        else:
            tnode = nodes_by_id[tid]
            if 0 <= tnode["head"] < len(tokens):
                if m.get("target_head") != tokens[tnode["head"]]["surface"]:
                    mod_issues.append(f"MODIFIER_TARGET_HEAD_MISMATCH:{m.get('target_head')}")
        for sp in m.get("source_spans") or ():
            if not (isinstance(sp, list) and len(sp) == 2 and 0 <= sp[0] < sp[1] <= text_len):
                mod_issues.append("MODIFIER_SPAN_OUT_OF_BOUNDS")
    checks["modifier_attachment"] = not mod_issues
    issues.extend(mod_issues)

    # Check explicit scope preservation (negation / volition / modal / no world writes).
    if require_complete_clause or root_node["category"] == "CLAUSE":
        scope_issues = _check_explicit_scopes(tokens, nodes_by_id, root_node, scopes, stem_lookup=stem_lookup)
        checks["explicit_scope_preservation"] = not scope_issues
        issues.extend(scope_issues)
    else:
        checks["explicit_scope_preservation"] = True

    valid = len(issues) == 0
    verdict = (
        "VALID_COMPLETE_CLAUSE" if (valid and root_node["category"] == "CLAUSE" and full_cov)
        else "VALID_PARTIAL" if valid
        else "INVALID_STRUCTURE"
    )
    return {
        "validator_version": VALIDATOR_VERSION,
        "valid": valid,
        "verified_syntax": valid,
        "verdict": verdict,
        "checks": checks,
        "issues": list(dict.fromkeys(issues)),
        "search_attempts_used": search_attempts,
        "bypassed_search": bypassed_search,
    }
