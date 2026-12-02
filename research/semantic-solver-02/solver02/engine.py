"""Codex, 2026-12-02. Graded interpretation over the live SS01 proposal paths."""
from contextvars import ContextVar
from dataclasses import asdict
from json import loads
from pathlib import Path
from time import perf_counter
from math import tanh

from scvc02.engine import canonical
from solver01.engine import SolverEngine
from .aliases import ExactSenseKeys
from .construction import ConstructionAnalysis, ConstructionRecoveryAnalysis, attach_knowledge
from .scoring import DEFAULT_WEIGHTS, MIN_MARGIN, MIN_SCORE, choose, identity, measure, score, valid_weights
from .search import GradedAnalysis, GradedRecoveryAnalysis

MODES = ("legacy-rank", "rank", "graded", "learned", "construction", "memory-only", "hybrid")
RANK_ONLY = frozenset(("legacy-rank", "rank", "memory-only"))


class GradedEngine(SolverEngine):
    def __init__(self, *args, mode="hybrid", weights=None, min_margin=None, min_score=None, **kwargs):
        if mode not in MODES:
            raise ValueError("unsupported semantic research arm")
        super().__init__(*args, **kwargs)
        self.mode = mode
        config_path = Path(__file__).with_name("weights.json")
        config = loads(config_path.read_bytes()) if mode == "hybrid" and config_path.is_file() else {}
        self.weights = valid_weights(config.get("weights",DEFAULT_WEIGHTS) if weights is None else weights)
        self.min_margin = config.get("min_margin",MIN_MARGIN) if min_margin is None else min_margin
        self.min_score = config.get("min_score",MIN_SCORE) if min_score is None else min_score
        if self.min_margin < 0:
            raise ValueError("margin must be nonnegative")
        self._request = ContextVar("graded_request")
        self.upstream_weights = {"role": 1.0, "lexical": .4, "open": 1.15, "construction": .5}
        self.analysis_type = GradedAnalysis
        self.recovery_type = GradedRecoveryAnalysis
        self.exact_sense_keys = None
        if mode in {"construction", "hybrid"}:
            self.analysis_type = ConstructionAnalysis
            self.recovery_type = ConstructionRecoveryAnalysis
            attach_knowledge(self)
            if "exact-aliases" not in self.disabled:
                self.exact_sense_keys = ExactSenseKeys(self.source_lexemes)

    def _work(self, args, forest):
        if self.mode in RANK_ONLY:
            return super()._work(args, forest)
        return self.analysis_type(*args, forest=forest)

    def _capacity(self, beam, budget):
        inherited = super()._capacity(beam, budget)
        if self.mode == "hybrid" and "compact-search" not in self.disabled:
            return max(beam, min(inherited, 24))
        return inherited

    def session(self, route="joint", budget=2048):
        if self.mode not in {"memory-only", "hybrid"} or "graded-memory" in self.disabled:
            return super().session(route, budget)
        from .memory import GradedSession
        return GradedSession(self, route, budget)

    def _record_recovery(self, works, surface, budget, context, trace, diagnostic, beam, forest):
        if self.mode in RANK_ONLY:
            return super()._record_recovery(works, surface, budget, context, trace, diagnostic, beam, forest)
        if any(row.complete and not row.uncertain for work in works
               for row in work.clause(0, len(surface))):
            return
        remaining = min(384, budget - sum(work.used for work in works))
        if remaining >= 32 and any(work.route == "b" for work in works):
            work = self.recovery_type(self, surface, "b", remaining, context or {}, trace,
                                      beam, diagnostic, forest=forest)
            work.lane = "inherited-b-recovery"
            works.append(work)

    def _ranked(self, works, normalized, text):
        rows = super()._ranked(works, normalized, text)
        if self.mode in RANK_ONLY or "root-order" in self.disabled:
            return rows
        def priority(row):
            local = self._local(row["graph"], works)[0]
            size = max(1, len(canonical(row["graph"])) // 110)
            thin = .15 if row["uncertain"] else 0.
            return -((local or 0.) + .42 * tanh(row["score"] / (6 * size)) - thin), canonical(row["graph"])
        return sorted(rows, key=priority)

    @staticmethod
    def _local(graph, works):
        key = canonical(graph)
        options = [work.local_scores[key] for work in works if key in work.local_scores]
        supported = [work._aggregate(graph, key) for work in works]
        value = max((value for value, count in supported if count), default=None)
        return value, options

    def _retain_roots(self, rows, forest, works, surface):
        context = self._request.get()
        context["works"] = works
        if self.mode != "hybrid" or "fragment-compaction" in self.disabled:
            return super()._retain_roots(rows, forest, works, surface)
        # Child proposals have already competed inside the generators. Roots
        # still intern their nested nodes. Only materialized debug copies of
        # child alternatives are omitted by this independent storage budget.
        fragments = [work.fragments for work in works]
        context["unmaterialized_fragments"] = 0
        try:
            for work, original in zip(works, fragments):
                limit = 48
                compact = []
                for span, batch in original:
                    selected = batch[:limit]
                    if selected:
                        compact.append((span,selected))
                    limit -= len(selected)
                    context["unmaterialized_fragments"] += len(batch) - len(selected)
                work.fragments = compact
            return super()._retain_roots(rows, forest, works, surface)
        finally:
            for work, original in zip(works,fragments):
                work.fragments = original

    def _validate(self, row, surface, observations):
        context = self._request.get()
        rows = []
        for derivation in row["derivations"]:
            evidence = derivation["evidence"]
            key = (row.get("forest_id") or canonical(row["graph"]), tuple(evidence), derivation["construction"])
            view = context["validation_cache"].get(key)
            if view is None or "validation-cache" in self.disabled:
                view = self.validator.validate(row["graph"], evidence, text=surface,
                                               construction=derivation["construction"],
                                               witnesses=observations.for_graph(row["graph"], evidence,
                                                                              self.frame_contract) if observations else None)
                context["validation_cache"][key] = view
            else:
                context["validation_hits"] += 1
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
                own_work = [work for work in works if work.route == witness["route"]
                            and work.lane == witness["lane"] and hasattr(work, "local_scores")]
                local, local_options = self._local(row["graph"], own_work)
                measures, features, hard, complete = measure(row, assessment, local,
                                                              "normalization" not in self.disabled, verbose)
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
        ordered = sorted(output, key=lambda row: (-row["score"], row["candidate_id"]))
        if self.exact_sense_keys is None:
            return ordered
        unique = {}
        for item in ordered:
            key, aliases = self.exact_sense_keys.graph(item["graph"])
            if key in unique:
                unique[key].setdefault("exact_alias_alternatives", []).append(
                    {"candidate_id":item["candidate_id"],"graph":item["graph"],"evidence":item["evidence"],
                     "derivations":item["derivations"],"source_keys":aliases})
            else:
                if aliases and verbose:
                    item["exact_source_keys"] = aliases
                unique[key] = item
        return list(unique.values())

    def parse(self, text, route="joint", budget=2048, context=None, trace=False, *, beam=16,
              display=12, diagnostic=False):
        start = perf_counter()
        received = {"rows": [], "works": (), "verbose": trace or diagnostic,
                    "validation_cache": {}, "validation_hits": 0, "unmaterialized_fragments": 0}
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
        parsed["trace"]["work_storage"] = {
            "independent_validator_cache_hits":received["validation_hits"],
            "child_alternatives_not_materialized_for_debug":received["unmaterialized_fragments"],
            "retention_width":self._capacity(beam,budget),
        }
        return parsed
