"""Codex, 2026-12-02. SCVC02 proposal feeds, proof decisions and state entry point."""
from collections import Counter
from dataclasses import replace
from functools import lru_cache
from time import perf_counter

from scvc02.composition import has_free_query
from scvc02.engine import (Analysis, Engine, MAX_LENGTH, SPAN_TRANSLATION, canonical, operator)

from .coverage import certify
from .binding import DelayedBindings
from .decision import decide
from .derive import derive
from .native_frames import SourceFrameMixin
from .recursive import RecursiveScopes
from .validator import GraphValidator, Validation
from .witnesses import ObservedWitnesses

STAGES = ("proof", "forest", "csp", "recursive", "native")


class ObservedAnalysis(RecursiveScopes, DelayedBindings, Analysis):
    """Observe SCVC02's real memoized span operations without changing their meaning."""
    def __init__(self, *args, forest=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.forest = forest
        self.nominal_saturation = set()
        self.pruning = []
        self.csp = Counter()
        self.justifications = {}
        self.fragments = []
        self.lane = "primary"
        self.slot_domains = lru_cache(None)(self.slot_domains)

    def nominal(self, lo, hi):
        rows = super().nominal(lo, hi)
        # The inherited nominal cap has no pre-retention callback.
        if len(rows) == 8:
            self.nominal_saturation.add((lo, hi))
        return rows

    def clause(self, lo, hi):
        previous = self.candidate_counts["discarded"]
        before = len(self.pruning)
        rows = super().clause(lo, hi)
        consumed = sum(record["discarded"] for record in self.pruning[before:])
        dropped = self.candidate_counts["discarded"] - previous - consumed
        if dropped > 0:
            self.pruning.append({"span": [lo, hi], "route": self.route, "discarded": dropped,
                                 "reason": "SPAN_RETENTION_CAPACITY", "capacity": self.beam})
        if self.forest is not None and (lo, hi) != (0, len(self.text)):
            self.fragments.append(((lo, hi), rows))
        return rows

    def report(self):
        return {**super().report(), "pruning": self.pruning, "generation_lane": self.lane,
                "possible_nominal_omissions": sorted(self.nominal_saturation)}


class RecoveryAnalysis(ObservedAnalysis):
    """A bounded second B generator, with the same validator and decision gate."""
    def constraint(self, lo, hi):
        yield from Analysis.constraint(self, lo, hi)


class SolverEngine(SourceFrameMixin, Engine):
    """Opt-in engine. The frozen engine and production routing stay outside this class."""
    def __init__(self, *args, stage="native", shadow=False, **kwargs):
        super().__init__(*args, native_frames=stage == "native", **kwargs)
        if stage not in STAGES:
            raise ValueError("unsupported solver stage")
        self.stage = stage
        self.shadow = shadow
        self.use_csp = stage in {"csp", "recursive", "native"} and "csp" not in self.disabled
        self.use_recursion = stage in {"recursive", "native"} and "recursion" not in self.disabled
        self.validator = GraphValidator(self.frame_contract)

    def _forest(self):
        if self.stage == "proof" or "forest" in self.disabled:
            return None
        from .forest import PackedForest
        return PackedForest(max_alternatives=512, max_nodes=4096)

    def _work(self, args, forest):
        return ObservedAnalysis(*args, forest=forest)

    def _capacity(self, beam, budget):
        if self.stage == "proof" or "retention" in self.disabled:
            return beam
        # Bounded capacity responds to the requested work budget. Any omission
        # at any span is reported before the final uniqueness decision.
        return max(beam, min(96, budget // 16))

    def _ranked(self, works, normalized, text):
        paths = {}
        for work in works:
            for item in work.clause(0, len(text)):
                g = item.graph
                if normalized.endswith("？") or normalized.rstrip("。！").endswith(("吗", "么")) or has_free_query(g):
                    g = operator("question", g)
                if text.startswith("请"):
                    g = operator("imperative", g)
                entry = paths.setdefault(canonical(g), [])
                entry.append((replace(item, graph=g), work.justifications.get(canonical(item.graph)), work.lane))
        rows = []
        for family in paths.values():
            leader = max((row for row, _, _ in family), key=lambda row: (row.complete, row.score))
            evidence = sorted({e for row, _, _ in family for e in row.evidence})
            routes = sorted({row.route for row, _, _ in family})
            rows.append({"graph": leader.graph, "routes": routes, "evidence": evidence,
                         "construction": leader.construction, "complete": leader.complete,
                         "score": leader.score + int(len(routes) == 2), "uncertain": leader.uncertain,
                         "derivations": [{"route": row.route, "evidence": row.evidence,
                                          "construction": row.construction, "complete": row.complete,
                                          "uncertain": row.uncertain,
                                          "premises": (canonical(proof),) if proof else (), "lane": lane}
                                         for row, proof, lane in family]})
        return sorted(rows, key=lambda row: (-row["complete"], -row["score"], canonical(row["graph"])))

    def parse(self, text, route="joint", budget=2048, context=None, trace=False,
              *, beam=16, display=12, diagnostic=False):
        if route not in {"a", "b", "joint"} or not 0 < budget <= 32768:
            raise ValueError("invalid route or budget")
        if not 1 <= display <= 256 or not 1 <= beam <= 256:
            raise ValueError("invalid display or beam")
        started = perf_counter()
        offsets = tuple(index for index, char in enumerate(text) if not char.isspace())
        normalized = "".join(text[i] for i in offsets).translate(SPAN_TRANSLATION)
        if len(normalized) > MAX_LENGTH:
            if "document-chunks" not in self.disabled:
                bundle = self.parse_document(normalized, offsets, route, budget, context, trace, beam, display, diagnostic)
                bundle["status"] = "PARTIAL"
                bundle["trace"]["solver_reason"] = "DOCUMENT_RELATION_GENERATOR_UNCERTIFIED"
                return bundle
            return {"status": "PARTIAL", "graph": None, "candidates": [], "bindings": {},
                    "trace": {"reason": "length_budget", "budget_exhausted": True}}
        surface = normalized.rstrip("。！？!")
        if surface.endswith(("吗", "么")) and not surface.endswith("什么"):
            surface = surface[:-1]
        routes = ("a", "b") if route == "joint" else (route,)
        forest = self._forest()
        works = [
            self._work((self, surface, arm, max(1, budget // len(routes)), context or {},
                        trace, self._capacity(beam, budget), diagnostic), forest)
            for arm in routes
        ]
        rows = self._ranked(works, normalized, surface)
        if self.stage == "native" and "recovery" not in self.disabled and self.use_csp:
            self._record_recovery(works, surface, budget, context, trace, diagnostic, beam, forest)
            if len(works) > len(routes):
                rows = self._ranked(works, normalized, surface)
        rows = self._retain_roots(rows, forest, works, surface)
        branches = [work.report() for work in works]
        observations = ObservedWitnesses(surface, branches) if trace else None
        assessments = [self._validate(row, surface, observations) for row in rows]
        incomplete = any(work.exhausted or work.pruning for work in works)
        incomplete = incomplete or (forest is not None and forest.truncated)
        covered = certify(surface, works, rows, not incomplete, context)
        status, graph, reason = decide(rows, assessments, covered)
        decision_status = status
        if self.shadow:
            selected = rows[0] if rows else None
            tied = selected and len(rows) > 1 and all(selected[k] == rows[1][k] for k in ("score", "complete"))
            old_exhausted = any(work.exhausted for work in works)
            status = ("AMBIGUOUS" if tied else "RESOLVED" if selected and selected["complete"] and not old_exhausted
                      else "PARTIAL" if selected or old_exhausted else "UNKNOWN")
            graph = selected["graph"] if selected and not tied else None
        detail = {"normalized": surface, "route": route, "used": sum(w.used for w in works),
                  "budget_exhausted": any(w.exhausted for w in works),
                  "ranked_count": len(rows), "solver_mode": self.stage, "shadow": self.shadow,
                  "coverage": covered.record(), "solver_reason": reason, "proof_status": decision_status,
                  "branches": branches}
        if forest is not None:
            detail["forest"] = forest.snapshot()
        if diagnostic:
            detail["pre_display"] = rows
            detail["validations"] = [view.as_dict() for view in assessments]
        if trace or diagnostic:
            detail["proof"] = derive(surface, rows, assessments, covered, decision_status, reason)
            detail["normalized_to_input_offsets"] = offsets[:len(surface)]
        detail["elapsed_ms"] = 1000 * (perf_counter() - started)
        return {"status": status, "graph": graph, "candidates": rows[:display],
                "bindings": graph.get("roles", {}) if graph else {}, "trace": detail,
                "lexical_views": self.lexical_views(surface)}

    def _retain_roots(self, rows, forest, works, surface):
        if forest is None:
            return rows
        span = (0, len(surface))
        for row in rows:
            for witness in row["derivations"]:
                forest.add(row["graph"], route=witness["route"], span=span, construction=witness["construction"],
                           evidence=witness["evidence"], score=row["score"], complete=witness["complete"],
                           uncertain=witness["uncertain"], premises=witness["premises"], lane=witness["lane"])
        for work in works:
            for fragment_span, fragments in work.fragments:
                for fragment in fragments:
                    forest.add(fragment.graph, route=work.route, span=fragment_span,
                               construction=fragment.construction, evidence=fragment.evidence,
                               score=fragment.score, complete=fragment.complete, uncertain=fragment.uncertain,
                               lane=work.lane)
            for omission in work.pruning:
                forest.note_omission(omission["reason"], route=work.route, span=omission["span"])
        return forest.ranked(span)

    def _record_recovery(self, works, surface, budget, context, trace, diagnostic, beam, forest):
        if any(row.complete and not row.uncertain for work in works
               for row in work.clause(0, len(surface))):
            return
        remaining = min(384, budget - sum(work.used for work in works))
        if remaining < 32 or not any(work.route == "b" for work in works):
            return
        work = RecoveryAnalysis(self, surface, "b", remaining, context or {}, trace,
                                beam, diagnostic, forest=forest)
        work.lane = "inherited-b-recovery"
        works.append(work)

    def _validate(self, row, surface, observations):
        if "validator" in self.disabled:
            return Validation(True, row["complete"], (), ())
        # Two routes must not turn incompatible evidence sets into a proof.
        views = [self.validator.validate(row["graph"], witness["evidence"], text=surface,
                                         construction=witness["construction"],
                                         witnesses=(observations.for_graph(row["graph"], witness["evidence"],
                                                                           self.frame_contract)
                                                    if observations else None))
                 for witness in row["derivations"]]
        return min(views, key=lambda v: (not v.valid, not v.complete, len(v.issues)))
