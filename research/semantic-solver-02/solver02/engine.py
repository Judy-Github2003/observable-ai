"""Codex, 2026-12-02. Graded interpretation over the live SS01 proposal paths."""
from contextvars import ContextVar
from dataclasses import asdict
from time import perf_counter

from scvc02.engine import canonical
from solver01.engine import SolverEngine
from .scoring import DEFAULT_WEIGHTS, MIN_MARGIN, MIN_SCORE, choose, identity, measure, score, valid_weights

MODES = ("legacy-rank", "rank", "graded", "learned", "memory-only", "hybrid")
RANK_ONLY = frozenset(("legacy-rank", "rank", "memory-only"))


class GradedEngine(SolverEngine):
    def __init__(self, *args, mode="hybrid", weights=None, min_margin=MIN_MARGIN, min_score=MIN_SCORE, **kwargs):
        if mode not in MODES:
            raise ValueError("unsupported semantic research arm")
        super().__init__(*args, **kwargs)
        self.mode = mode
        self.weights = valid_weights(DEFAULT_WEIGHTS if weights is None else weights)
        self.min_margin = min_margin
        self.min_score = min_score
        self._request = ContextVar("graded_request")
        self.upstream_weights = {"role": 1.0, "lexical": .4, "open": 1.15, "construction": .5}

    def _retain_roots(self, rows, forest, works, surface):
        context = self._request.get()
        context["works"] = works
        return super()._retain_roots(rows, forest, works, surface)

    def _validate(self, row, surface, observations):
        context = self._request.get()
        rows = []
        for derivation in row["derivations"]:
            evidence = derivation["evidence"]
            view = self.validator.validate(row["graph"], evidence, text=surface,
                                           construction=derivation["construction"],
                                           witnesses=observations.for_graph(row["graph"], evidence,
                                                                          self.frame_contract) if observations else None)
            rows.append((dict(row, evidence=evidence, construction=derivation["construction"],
                              uncertain=derivation["uncertain"]), view, derivation))
        assessment = min((view for _, view, _ in rows), key=lambda v: (not v.valid, not v.complete, len(v.issues)))
        context["rows"].append(rows)
        return assessment

    def _interpret(self, collected, works, verbose):
        output = []
        for alternatives in collected:
            # Upstream callbacks can provide normalized factors without
            # changing or redefining the frozen Candidate payload.
            ranked = []
            for row, assessment, witness in alternatives:
                key = canonical(row["graph"])
                own_work = [work for work in works if work.route == witness["route"]
                            and work.lane == witness["lane"] and hasattr(work, "local_scores")]
                local_options = [work.local_scores[key] for work in own_work if key in work.local_scores]
                local = max((entry["recursive_score"] for entry in local_options), default=None)
                measures, features, hard, complete = measure(row, assessment, local,
                                                              "normalization" not in self.disabled)
                if hard and self.mode != "legacy-rank":
                    continue
                actual = (row["score"] + 1000 * bool(row["complete"])
                          if self.mode == "legacy-rank" else score(self.weights, measures))
                item = dict(row, score=actual, inherited_score=row["score"], complete=complete,
                            features=measures, issues=[asdict(issue) for issue in assessment.issues],
                            hard_rejections=hard, proof_qualified=assessment.complete and not row["uncertain"])
                if verbose:
                    item["factor_trace"] = [dict(asdict(f), weight=self.weights[f.name],
                                                  contribution=(self.weights[f.name] * f.value / f.normalizer
                                                                if f.value is not None else None))
                                            for f in features]
                    item["upstream_factor_trace"] = local_options
                ranked.append(item)
            if ranked:
                lead = max(ranked, key=lambda item: (item["score"], item["complete"]))
                output.append(dict(lead, candidate_id=identity(lead["graph"])))
        return sorted(output, key=lambda row: (-row["score"], row["candidate_id"]))

    def parse(self, text, route="joint", budget=2048, context=None, trace=False, *, beam=16,
              display=12, diagnostic=False):
        start = perf_counter()
        received = {"rows": [], "works": ()}
        token = self._request.set(received)
        try:
            parsed = super().parse(text, route, budget, context, trace,
                                   beam=beam, display=display, diagnostic=diagnostic)
        finally:
            self._request.reset(token)
        ranked = self._interpret(received["rows"], received["works"], trace)
        coverage = parsed["trace"].get("coverage", {})
        strict_status = parsed["status"] if self.mode in RANK_ONLY else "UNCERTIFIED_GENERATOR_CHANGE"
        decision = choose(ranked, strict_status, parsed.get("graph"),
                          limited=not coverage.get("search_exhaustive", False),
                          min_margin=self.min_margin, min_score=self.min_score)
        top = ranked[0] if ranked else None
        if not ranked and (parsed.get("graph") or {}).get("kind") == "document":
            decision["status"] = "PARTIAL"
        graph = (top["graph"] if top and decision["accepted"] else
                 parsed["graph"] if decision["status"] == "PARTIAL" and not top else None)
        parsed.update(status=decision["status"], graph=graph, best=top, decision=decision,
                      interpretations=ranked, candidates=ranked[:display],
                      bindings=graph.get("roles", {}) if graph else {})
        parsed["trace"].update(strict_reference_status=strict_status, elapsed_ms=(perf_counter() - start) * 1000)
        return parsed
