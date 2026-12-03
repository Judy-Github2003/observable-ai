"""True zero-search D / tampered D2 structural injection for FDA-04A.

Author: Antigravity (Gemini 4 Neon), 2026-12-03.
Reason: compile teacher-reviewed structural reference trees directly into
gsc01.syntax.v1 objects WITHOUT calling chart search (search_attempts == 0)
and WITHOUT legacy valency gating; generate paired tampered D2 mutations
(wrong span, wrong head, missing coverage, cycle, reused child, duplicate ID,
overlapping role binding, missing required slot, dropped scope, forged edge,
orphan node, world-fact write) to prove independent validator fidelity.
"""
import copy
from collections import Counter

from gsc01.adapter import adapt_request, stable_digest, stem_evidence
from gsc01.constructor import Node, _leaf_node, _apply_rule, export_syntax, extract_structure
from gsc01.rules import RULE_BY_KEY, leaf_options
from gsc01.runtime import predict as gsc_predict

INJECTION_VERSION = "fda04a.injection.v1"

FAULT_KINDS = (
    "WRONG_SPAN",
    "WRONG_HEAD",
    "MISSING_COVERAGE",
    "CYCLE_CHILD",
    "REUSED_CHILD",
    "DUPLICATE_NODE_ID",
    "OVERLAPPING_ROLE_BINDING",
    "MISSING_REQUIRED_SLOT",
    "SCOPE_DROPPED",
    "FORGED_EDGE",
    "ORPHAN_NODE",
    "WORLD_FACT_WRITE",
)


def _select_leaf_option(token, cat, pos, *, stem_lookup=None):
    """Find matching leaf option for a teacher-specified (cat, pos) without chart search."""
    opts = leaf_options(token, stem_lookup=stem_lookup)
    for o in opts:
        if o[0] == cat and o[1] == pos:
            return o
    for o in opts:
        if o[0] == cat:
            return (cat, pos, o[2], dict(o[3], pos=pos))
    # Even for an unattested open category in teacher D reference, build an explicit honest leaf
    # so teacher reference projection does not depend on dictionary quirks.
    feat = {"pos": pos, "surface": token["surface"], "location": False, "teacher_leaf": True}
    if pos == "PRON":
        feat["is_pron"] = True
    elif pos == "PROPN":
        feat["is_propn"] = True
    elif pos == "NOUN":
        feat["is_common_noun"] = True
    return (cat, pos, 1.0, feat)


def build_reference_bundle(tokens, tree_spec, *, stem_lookup=None):
    """Directly compile an explicit teacher tree spec into (syntax, core, modifiers, scopes).

    Zero chart search; zero ValencyProvider calls!
    Tree spec format:
      - Leaf: [token_index, category, ud_pos]
      - Internal node: [rule_key, child_spec_1, ...]
    """
    def visit(spec):
        if not isinstance(spec, (list, tuple)) or not spec:
            raise ValueError("malformed tree_spec node")
        head = spec[0]
        if type(head) is int:
            idx, cat, pos = spec
            if not (0 <= idx < len(tokens)):
                raise ValueError(f"leaf token index {idx} out of range")
            opt = _select_leaf_option(tokens[idx], cat, pos, stem_lookup=stem_lookup)
            return _leaf_node(idx, opt)
        rule_key = head
        if rule_key not in RULE_BY_KEY:
            raise ValueError(f"unknown GSC-01 rule in reference tree: {rule_key}")
        kids = tuple(visit(ch) for ch in spec[1:])
        for a, b in zip(kids, kids[1:]):
            if a.bounds[1] != b.bounds[0]:
                raise ValueError(f"reference children do not partition span at {rule_key}")
        node, reason = _apply_rule(RULE_BY_KEY[rule_key], kids, tokens)
        if node is None:
            raise ValueError(f"reference projection rejected at {rule_key}: {reason}")
        return node

    root = visit(tree_spec)
    syntax = export_syntax(root, tokens, status="TEACHER_REFERENCE_UNVERIFIED")
    core, modifiers, scopes = extract_structure(root, tokens, stem_lookup=stem_lookup)
    return {
        "syntax_object": syntax,
        "core_object": core,
        "modifiers_object": modifiers,
        "scopes_object": scopes,
    }


def tamper_bundle(bundle, fault_kind):
    """Apply a specific structural/scope corruption to a valid D bundle to produce D2."""
    if fault_kind not in FAULT_KINDS:
        raise ValueError(f"unknown D2 fault kind: {fault_kind}")
    b = copy.deepcopy(bundle)
    syn = b["syntax_object"]
    nodes = syn["nodes"]
    by_id = {n["id"]: n for n in nodes}
    root = by_id[syn["root"]]

    if fault_kind == "WRONG_SPAN":
        root["span"][0] += 1
    elif fault_kind == "WRONG_HEAD":
        # Move root head index to an index outside its head child's range (e.g. subject index 0).
        if root["head"] != 0:
            root["head"] = 0
        else:
            root["head"] = root["token_range"][1]
    elif fault_kind == "MISSING_COVERAGE":
        # Shrink root's rightmost leaf token_range or drop root's coverage of last token.
        root["token_range"][1] -= 1
    elif fault_kind == "CYCLE_CHILD":
        # Create a direct cycle: attach root as child of one of its children.
        child = by_id[root["children"][0]]
        child["children"].append(root["id"])
    elif fault_kind == "REUSED_CHILD":
        # Replace second child of root with first child (same node reused twice).
        if len(root["children"]) >= 2:
            root["children"][1] = root["children"][0]
        else:
            root["children"].append(root["children"][0])
    elif fault_kind == "DUPLICATE_NODE_ID":
        nodes.append(copy.deepcopy(nodes[0]))
    elif fault_kind == "OVERLAPPING_ROLE_BINDING":
        # Corrupt core so object points to the subject node (or subject == predicate if no object).
        core = b["core_object"]
        if core and core.get("objects"):
            core["objects"][0] = copy.deepcopy(core["subject"])
        elif core:
            core["predicate"] = copy.deepcopy(core["subject"])
    elif fault_kind == "MISSING_REQUIRED_SLOT":
        # Delete the VP/predicate or object binding from the clause/VP node.
        cur = root
        while cur["rule"] in {"gsc-clause-end", "gsc-clause-time-front", "gsc-clause-pp-front"}:
            cur = by_id[cur["bindings"]["clause"]]
        if cur["rule"] == "gsc-clause-svo":
            vp = by_id[cur["bindings"]["vp"]]
            if "object" in vp["bindings"]:
                del vp["bindings"]["object"]
            else:
                del cur["bindings"]["subject"]
        else:
            del cur["bindings"]["subject"]
    elif fault_kind == "SCOPE_DROPPED":
        # Remove all non-asserted scopes (NEGATION/VOLITION/MODAL) from scopes_object!
        b["scopes_object"] = [
            s for s in b["scopes_object"]
            if s.get("kind") not in {"NEGATION", "VOLITION", "MODAL", "SCOPE_UNKNOWN"}
        ]
        # If this sentence had no non-asserted scope, also inject a forged verified_fact=True?
        # Caller picks a negated/volition/modal item for SCOPE_DROPPED; assert non-empty removal!
        if len(b["scopes_object"]) == len(bundle["scopes_object"]):
            raise ValueError("SCOPE_DROPPED requires a reference with a non-asserted scope")
    elif fault_kind == "FORGED_EDGE":
        syn["edges"].append({"source": syn["root"], "target": nodes[-1]["id"], "relation": "forged_edge"})
    elif fault_kind == "ORPHAN_NODE":
        orphan = copy.deepcopy(nodes[-1])
        orphan["id"] = "orphan:" + stable_digest(orphan)[:16]
        nodes.append(orphan)
    elif fault_kind == "WORLD_FACT_WRITE":
        if b["scopes_object"]:
            b["scopes_object"][0]["verified_fact"] = True
        else:
            b["scopes_object"].append({
                "id": "scope:tampered", "kind": "ASSERTED", "target": syn["root"],
                "source_spans": [root["span"]], "commitment": "textual_assertion", "verified_fact": True,
            })

    return b


def run_d_d2_suite(d_specs, env):
    """Run all D (valid reviewed references) and paired D2 (tampered) through GSC-01 + FDA-04A.

    Verifies for every single item:
      - search_attempts == 0 and bypassed_search == True
      - projection failures, structural validation pass/fail, and post-hoc license status
        are reported SEPARATELY.
    """
    summary = Counter()
    license_dist = Counter()
    d2_fault_results = Counter()
    records = []

    for item in d_specs:
        summary["total_cases"] += 1
        row_base = {"id": item["id"], "text": item["text"], "tokens": item["tokens"]}
        stem_fn = lambda w: stem_evidence(w, env)
        try:
            _raw, tokens, _meta = adapt_request(row_base, env, arm="D")
            bundle = build_reference_bundle(tokens, item["tree_spec"], stem_lookup=stem_fn)
        except Exception as exc:
            summary["d_projection_failures"] += 1
            records.append({
                "id": item["id"], "text": item["text"], "projected": False,
                "projection_error": str(exc),
            })
            continue

        summary["d_projected"] += 1
        d_row = row_base | bundle
        d_res = gsc_predict(d_row, env, arm="D", compat=True, observe=True)
        d_val = d_res["structural_validation"]
        d_lic = d_res["license_status"]
        d_zero = (d_res["evidence"]["search_attempts"] == 0 and d_res["evidence"]["bypassed_search"] is True
                  and d_val["search_attempts_used"] == 0 and d_val["bypassed_search"] is True)
        summary["d_zero_search_verified"] += int(d_zero)
        summary["d_valid_passed"] += int(bool(d_val["valid"]))
        summary["d_valid_failed"] += int(not d_val["valid"])
        license_dist[d_lic["status"]] += 1

        fault = item["d2_fault"]
        d2_bundle = tamper_bundle(bundle, fault)
        d2_row = row_base | d2_bundle
        d2_res = gsc_predict(d2_row, env, arm="D2", compat=True, observe=True)
        d2_val = d2_res["structural_validation"]
        d2_zero = (d2_res["evidence"]["search_attempts"] == 0 and d2_res["evidence"]["bypassed_search"] is True
                   and d2_val["search_attempts_used"] == 0 and d2_val["bypassed_search"] is True)
        rejected = not d2_val["valid"]
        summary["d2_zero_search_verified"] += int(d2_zero)
        summary["d2_rejected"] += int(rejected)
        summary["d2_false_pass"] += int(not rejected)
        d2_fault_results[f"{fault}:{'REJECTED' if rejected else 'FALSE_PASS'}"] += 1

        records.append({
            "id": item["id"],
            "text": item["text"],
            "projected": True,
            "d_valid": bool(d_val["valid"]),
            "d_issues": d_val["issues"],
            "d_zero_search": d_zero,
            "d_license_status": d_lic["status"],
            "d_gsc_grants_final_accept": d_res["admission"]["gsc_grants_final_accept"],
            "d_trace_id": d_res["trace_id"],
            "d2_fault": fault,
            "d2_rejected": rejected,
            "d2_issues": d2_val["issues"],
            "d2_zero_search": d2_zero,
            "d2_trace_id": d2_res["trace_id"],
        })

    return {
        "injection_version": INJECTION_VERSION,
        "summary": dict(summary),
        "d_license_distribution": dict(license_dist),
        "d2_fault_results": dict(d2_fault_results),
        "d_target_met": summary["d_valid_passed"] >= 18 and summary["total_cases"] >= 20,
        "d2_target_met": summary["d2_rejected"] == summary["d_projected"] and summary["d_projected"] >= 20,
        "records": records,
    }
