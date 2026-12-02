"""Opt-in chart study for native HowNet lexical candidates. Codex, 2026-12-02."""
from .runtime import Student
from .source_lattice import SourceLattice
from .store import digest


class LatticeStudent(Student):
    def __init__(self, release, **options):
        super().__init__(release, **options)
        self.lexicon = SourceLattice(self.lexicon, release.store, release.prior.chart)

    def analyze(self, text):
        outcome = super().analyze(text)
        trace = outcome["trace"]
        chart = trace.get("chart")
        ancestry = set(chart["trace"][-1]["best_ancestry"]) if chart and outcome["status"] == "RESOLVED" else set()
        selected = sorted({edge["sense_id"] for edge in trace.get("lexical", ())
                           if edge.get("node") in ancestry and
                           (edge.get("sense_id") or "").startswith("OA:SC02:")})
        if selected:
            trace["sc02_source_class_ids"] = selected
            calls = []
            for identity in selected:
                read = self.knowledge_by_id(identity)
                if read["result"] is None:
                    raise ValueError("selected source class cannot be reproduced")
                calls.append({"identity": identity, "batch": read["result"]["batch_id"],
                              "evidence_ids": read["result"]["evidence_ids"],
                              "invocation_digest": digest(read["native_trace"])})
            trace["sc02_source_class_receipts"] = calls
            trace.pop("trace_sha256", None)
            trace["trace_sha256"] = digest(trace)
        return outcome
