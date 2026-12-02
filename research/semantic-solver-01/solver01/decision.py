"""Codex, 2026-12-02. Proof-based resolution for the SCVC02 research overlay."""
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Coverage:
    family: str | None
    complete: bool
    reason: str
    search_exhaustive: bool

    def record(self):
        return {"family": self.family, "candidate_generation_complete": self.complete,
                "basis": self.reason, "search_exhaustive": self.search_exhaustive}


def decide(records, validations, coverage):
    """Resolve exactly one globally supported interpretation in a closed family."""
    complete = [row for row, view in zip(records, validations)
                if view.valid and view.complete and not row["uncertain"]]
    supported = [row for row, view in zip(records, validations) if view.valid]
    if len(complete) > 1:
        return "AMBIGUOUS", None, "MULTIPLE_VALID_COMPLETE_GRAPHS"
    if (len(complete) == 1 and coverage.complete and coverage.search_exhaustive
            and all((view.complete and not row["uncertain"]) or not view.valid
                    for row, view in zip(records, validations))):
        return "RESOLVED", complete[0]["graph"], "UNIQUE_IN_CERTIFIED_FAMILY"
    if supported or not coverage.search_exhaustive:
        graph = (complete or supported)[0]["graph"] if supported else None
        return "PARTIAL", graph, ("SEARCH_INCOMPLETE" if not coverage.search_exhaustive else
                                  "GENERATOR_UNCERTIFIED" if not coverage.complete else "OPEN_ALTERNATIVES")
    return "UNKNOWN", None, "NO_SUPPORTED_GRAPH"
